"""Doing things out of the user's sight: email with no window, attachments saved, email heads-ups, and Spotify put back."""
import json
import types
from datetime import datetime, timedelta

import pytest
from test_outlook import Mail, brain_with, office  # noqa: F401 (the fixture)

from jarvis.actions import Action, ActionError, ActionRunner, Plan, everyday, music
from jarvis.actions import outlook as ol
from jarvis.conversation import hidden, shown
from jarvis.mail_alerts import MailAlerts, asked

ABBAS = Action("email_draft", to="Abbas Hourani", subject="Well done", text="Hi Abbas,\n\nYou did well.\n\nThanks,")


@pytest.fixture
def mailer(office):  # noqa: F811
    m = ol.Outlook()
    m.sent_check_seconds = 0.02
    return m


def write(mailer, *more):
    b = brain_with(mailer)
    return b, b.actions.run(Plan(actions=[ABBAS, *more]))


# ---------- email ----------
def test_an_email_is_written_read_back_and_sent_with_no_window(office, mailer):  # noqa: F811
    b, said = write(mailer)
    assert said == "It's to Abbas Hourani, about Well done. It says: You did well. Shall I send it?"
    assert not office.windows and not office.explorers and len(office.folders[ol.DRAFTS].mails) == 1
    assert b.instant("yes").text == "Sent to Abbas Hourani."
    assert not office.windows and not office.explorers and not office.folders[ol.DRAFTS].mails
    assert len(office.folders[ol.SENT].mails) == 1


def test_a_window_is_the_last_resort_for_an_email_that_does_not_leave(office, mailer):  # noqa: F811
    office.delivers = ol.OUTBOX
    b, _ = write(mailer)
    assert "hasn't left yet" in b.instant("yes").text and office.explorers


@pytest.mark.parametrize("said", ["show me the email", "Can I see it first?", "open it", "let me see the draft"])
def test_show_me_the_email_opens_it_and_still_waits(office, mailer, said):  # noqa: F811
    b, _ = write(mailer)
    assert b.instant(said).text == "It's open on your screen. Shall I send it?"
    assert len(office.windows) == 1 and office.explorers
    assert b.instant("yes").text == "Sent to Abbas Hourani." and office.open


def test_it_can_be_shown_and_sent_after_a_no(office, mailer):  # noqa: F811
    b, _ = write(mailer)
    assert b.instant("no").text == "Understood. It's in your Drafts."
    assert "open on your screen" in b.instant("show me the email").text and len(office.windows) == 1
    said = b.instant("send it").text
    assert said.endswith("Shall I send it?") and not office.folders[ol.SENT].mails
    assert b.instant("yes").text == "Sent to Abbas Hourani."


def test_delete_it_throws_the_draft_away(office, mailer):  # noqa: F811
    b, _ = write(mailer)
    assert "thrown it away" in b.instant("delete it").text and not office.folders[ol.DRAFTS].mails
    assert not b.actions.recent_draft() and b.instant("send it") is None


def test_a_draft_sent_or_deleted_in_outlook_is_not_sent_again(office, mailer):  # noqa: F811
    b, _ = write(mailer)
    office.folders[ol.DRAFTS].mails[0].Send()
    assert b.instant("yes").text == "Sent to Abbas Hourani." and len(office.folders[ol.SENT].mails) == 1
    b, _ = write(mailer)
    office.folders[ol.DRAFTS].mails[0].Delete()
    assert "no longer there" in b.instant("yes").text and len(office.folders[ol.SENT].mails) == 1


def test_a_draft_outlives_outlook_being_closed(office, mailer):  # noqa: F811
    b, _ = write(mailer)
    office.open = False
    assert b.instant("yes").text == "Sent to Abbas Hourani." and office.starts == 2 and not office.windows


def test_a_change_rewrites_the_same_draft_out_of_sight(office, mailer):  # noqa: F811
    write(mailer)
    office.folders[ol.DRAFTS].mails[0].Body = "My own words"
    assert mailer.shown_draft()["body"] == "My own words"
    mailer.draft("Abbas Hourani", "Well done", "Shorter", again=True)
    assert [m.Body for m in office.folders[ol.DRAFTS].mails] == ["Shorter"] and not office.windows


def test_a_reply_is_read_back_too(office, mailer):  # noqa: F811
    m = Mail(office, "Me", "Lunch", "Free Thursday?")
    m.SenderName, m.EntryID = "Sara", "in1"
    office.folders[ol.INBOX].mails.append(m)
    said = mailer.reply("Sara", "Hi Sara,\n\nYes, at one.\n\nBest,\nMohammed Alsalem")
    assert said == "Your reply to Sara, about Lunch. It says: Yes, at one. Shall I send it?" and not office.windows


def test_a_long_email_is_read_in_part():
    said = ol._gist("Dear Sir,\n" + "word " * 200)
    assert said.startswith("It starts: word") and len(said.split()) < 50 and said.endswith("read it all.")
    assert ol._gist("Thanks for the notes") == "It says: Thanks for the notes."


def test_asked_to_see_it_the_plan_opens_it(office, mailer):  # noqa: F811
    said = brain_with(mailer).actions.run(Plan(actions=[Action("email_draft", "show", "Hi", "Abbas Hourani", "Well done")]))
    assert "open on screen" in said and len(office.windows) == 1


def test_someone_not_in_the_contacts_is_asked_about(office, mailer, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ol.Outlook, "_resolve", staticmethod(lambda mail: ["Berson"]))
    said = mailer.draft("Berson", "Hello", "Hi")
    assert "couldn't find Berson in your contacts" in said and not office.windows


# ---------- attachments ----------
def attachment(name, kind=1, cid=None):
    def prop(which):
        if which == ol.CONTENT_ID and cid:
            return cid
        raise RuntimeError("not found")
    return types.SimpleNamespace(FileName=name, Type=kind, PropertyAccessor=types.SimpleNamespace(GetProperty=prop),
                                 SaveAsFile=lambda path: open(path, "w").close())


def test_what_is_attached_is_saved_without_the_logo_or_overwriting(office, mailer, tmp_path):  # noqa: F811
    m = Mail(office, "Mr Tamer", "Essay")
    all_ = [attachment("logo.png", cid="logo1"), attachment("Essay.docx"), attachment("..\\..\\bad.txt")]
    m.HTMLBody, m.Attachments = '<img src="cid:logo1">', types.SimpleNamespace(Count=3, Item=lambda i: all_[i - 1])
    office.folders[ol.SENT].mails.append(m)
    (tmp_path / "Essay.docx").write_text("mine")
    whose, saved = mailer.save_attachments("Tamer", folder=tmp_path)
    assert whose.startswith("to Mr Tamer") and [p.name for p in saved] == ["Essay (2).docx", "_.._bad.txt"]
    assert all(p.parent == tmp_path and p.exists() for p in saved) and (tmp_path / "Essay.docx").read_text() == "mine"
    assert [p.name for p in mailer.save_attachments("Tamer", only="essay", folder=tmp_path)[1]] == ["Essay (3).docx"]
    with pytest.raises(ActionError, match="couldn't find an email"):
        mailer.save_attachments("Nobody", folder=tmp_path)


@pytest.mark.parametrize("said, who, where", [
    ("Save the attachment from Sara's email", "Sara", "inbox"), ("download the files from the email I sent to Mr Tamer", "Mr Tamer", "sent"),
    ("save the attachments from the latest email from Ms Dina", "Ms Dina", "inbox"),
])
def test_asking_for_an_attachment(said, who, where):
    (a,) = everyday.asked(said)
    assert (a.tool, a.target, a.to) == ("email_save", who, where)


@pytest.mark.parametrize("said", ["delete it", "scrap that", "throw it away", "no, delete the draft"])
def test_the_ways_to_throw_a_draft_away(office, mailer, said):  # noqa: F811
    b, _ = write(mailer)
    assert "thrown it away" in b.instant(said).text


# ---------- heads-ups ----------
@pytest.mark.parametrize("said, who, kind", [
    ("can you keep watching for an email from Mr Tamer with my feedback on the essay?", "Mr Tamer", "on"),  # from the log
    ("Watch for an email from Mr Tamer", "Mr Tamer", "on"), ("tell me when Sara emails me", "Sara", "on"),
    ("Let me know if I get an email from Ms Dina about the IA", "Ms Dina", "on"),
    ("tell me when an email from Sara comes in", "Sara", "on"), ("let me know when Sara replies to my email", "Sara", "on"),
    ("stop watching for emails", "", "off"), ("stop watching for emails from Mr Tamer", "Mr Tamer", "off"),
    ("don't tell me when Sara emails me", "Sara", "off"), ("whose emails are you watching for", "", "list"),
])
def test_asking_for_them(said, who, kind):
    a = asked(said)
    assert (a.tool, a.target, a.text) == ("email_alerts", who, kind)


@pytest.mark.parametrize("said", ["tell me when Abbas messages me", "check my email", "any emails from Sara?", "tell me when he emails me",
                                  "email Sara to tell me when she arrives", "stop", "read the email from Sara", "wait for me", "who are you?"])
def test_other_talk_is_not_for_them(said):
    assert asked(said) is None


NOW = datetime(2026, 12, 23, 1, 40, 30)


def mail(i, sender, subject="Hi", at=NOW, address=""):
    return {"id": i, "sender": sender, "address": address, "subject": subject, "at": at.replace(second=0, microsecond=0), "important": False, "bulk": False}


class Inbox:
    def __init__(self): self.mails, self.asked = [], []
    def unread_since(self, since, most, launch):
        self.asked.append(launch)
        return [m for m in self.mails if m["at"] >= since]


@pytest.fixture
def alerts(tmp_path):
    a = MailAlerts(Inbox(), tmp_path / "watch.json", now=lambda: NOW)
    a.act(Action("email_alerts", "Mr Tamer", text="on"))
    return a


def test_an_email_from_someone_picked_is_said_once(alerts, tmp_path):
    alerts.outlook.mails = [mail("a", "Tamer Haddad", "Your essay"), mail("b", "Newsletter"),
                            mail("old", "Tamer Haddad", at=NOW - timedelta(hours=1))]
    alerts.look()
    said = alerts.words(alerts.due())
    assert shown(said) == "Tamer Haddad has emailed you, about Your essay. To hear it, say read it."
    assert "Your essay" not in hidden(said) and alerts.just_told() == "Tamer Haddad"
    alerts.look()
    assert not alerts.due()
    again = MailAlerts(alerts.outlook, tmp_path / "watch.json", now=lambda: NOW)  # after a restart
    again.look()
    assert not again.due() and "Your essay" not in (tmp_path / "watch.json").read_text(encoding="utf-8")


def test_one_read_meanwhile_is_not_said(alerts):
    alerts.outlook.mails = [mail("a", "Tamer Haddad")]
    alerts.quiet = lambda: True
    alerts.look()
    assert not alerts.due()
    alerts.quiet, alerts.outlook.mails = (lambda: False), []
    alerts.look()
    assert not alerts.due()


def test_an_address_counts_and_nobody_is_watched_by_default(alerts, tmp_path):
    alerts.outlook.mails = [mail("a", "T. H.", address="tamer.haddad@school.edu")]
    alerts.look()
    assert alerts.due()
    none = MailAlerts(Inbox(), tmp_path / "other.json")
    assert none.look() and not none.outlook.asked


def test_stopping_drops_what_was_waiting(alerts):
    alerts.outlook.mails = [mail("a", "Tamer Haddad")]
    alerts.look()
    assert alerts.act(Action("email_alerts", text="off")) == "I've stopped watching for email from Mr Tamer." and not alerts.due()
    with pytest.raises(ActionError):
        alerts.act(Action("email_alerts", "anyone", text="on"))


def test_read_it_reads_the_one_he_spoke_up_about(alerts):
    alerts.outlook.mails = [mail("a", "Tamer Haddad")]
    alerts.look(); alerts.due()
    read = []
    r = ActionRunner(types.SimpleNamespace(), types.SimpleNamespace(read=lambda who: read.append(who) or "It says hello.", has_draft=False))
    r.mail_alerts = alerts
    assert r.quick("yes, read it to me") == "It says hello." and read == ["Tamer Haddad"]


# ---------- Spotify ----------
def test_spotify_leaves_the_user_where_they_were(monkeypatch):
    at, put_back, minimised = {"front": 1, "small": True}, [], []
    monkeypatch.setattr(music, "IS_WINDOWS", True)
    monkeypatch.setattr(music, "_windows", lambda: [(7, "Spotify")])
    monkeypatch.setattr(music, "_in_front", lambda: at["front"])
    monkeypatch.setattr(music, "_minimised", lambda w: at["small"])
    monkeypatch.setattr(music, "_minimise", minimised.append)
    monkeypatch.setattr(music, "_to_front", lambda w: (put_back.append(w), at.update(front=w)))

    def play(pc, what, hint):
        at.update(front=7, small=False)
        raise ActionError("nothing started")
    monkeypatch.setattr(music, "_play", play)
    with pytest.raises(ActionError):
        music.play(None, "Drake")
    assert put_back == [1] and minimised == [7]
    at.update(front=7, small=False)  # he is using Spotify itself
    with pytest.raises(ActionError):
        music.play(None, "Drake")
    assert put_back == [1] and minimised == [7]
