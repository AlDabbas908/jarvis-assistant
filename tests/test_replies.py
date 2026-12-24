"""Who is waiting for a reply, and what to say back (replies.py): what is understood, what is looked at, and that nothing goes without a yes."""
import json
import re
from datetime import datetime, timedelta

import pytest
from test_chats import msg
from test_messages import CHROME, FakeWhatsApp, browser, chat, make, site  # noqa: F401
from test_outlook import Mail, mailer, office  # noqa: F401
from test_web_mail import mail, needs_chrome  # noqa: F401

from jarvis.actions import outlook as ol
from jarvis.actions.outlook import Sending
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import TOOLS, Action, Plan, planner_prompt
from jarvis.chats import Chats
from jarvis.conversation import hidden, shown
from jarvis.own_chrome import ChromeError
from jarvis.replies import Replies, asked, days_ago


# ---------- understanding ----------
@pytest.mark.parametrize("said,where", [
    ("Who needs a reply?", ""), ("Hey Jarvis, who's waiting for a reply from me?", ""), ("who is waiting on me", ""), ("who am I ignoring?", ""), ("who haven't I replied to?", ""),
    ("who do I need to reply to?", ""), ("who do I still need to get back to", ""), ("do I owe anyone a reply?", ""), ("is anyone waiting for a reply?", ""), ("does anyone need an answer from me?", ""),
    ("have I forgotten to reply to anyone?", ""), ("anyone I haven't answered yet?", ""), ("what messages do I need to answer?", ""), ("who have I left on read?", ""), ("who do I owe a reply?", ""),
    ("who needs a reply on WhatsApp?", "whatsapp"), ("which emails do I need to reply to?", "email"), ("any emails I haven't answered?", "email"), ("who's waiting for a reply by email", "email")])
def test_asking_who_is_waiting(said, where):
    a = asked(said)
    assert a and (a.tool, a.target) == ("reply_owed", where)


KNOWN = lambda name: name == "Abbas"  # noqa: E731


@pytest.mark.parametrize("said,who,app,talking", [
    ("What should I say back?", "", "", False), ("what do I say back to him?", "", "", True), ("What should I reply?", "", "", False), ("how should I reply to that?", "", "", True),
    ("what would you say back?", "", "", False), ("suggest a reply", "", "", False), ("give me some replies", "", "", False), ("help me reply to Abbas", "Abbas", "", False),
    ("what should I say?", "", "", True), ("how do I answer that?", "", "", True), ("what should I say to that", "", "", True),
    ("What should I say to Abbas?", "Abbas", "", False), ("what should I say back to Omar on WhatsApp", "Omar", "whatsapp", False), ("what should I reply to Omar?", "Omar", "", False),
    ("how should I reply to Ms Dina?", "Ms Dina", "email", False), ("what should I reply to the email from Sara?", "Sara", "email", False), ("suggest a reply to Sara's email", "Sara", "email", False),
    ("how should I answer this email?", "", "email", False)])
def test_asking_what_to_say(said, who, app, talking):
    a = asked(said, KNOWN, talking)
    assert a and (a.tool, a.target, a.to) == ("reply_ideas", who, app)


@pytest.mark.parametrize("said", [
    "what should I say?", "how should I answer this question?", "how do I answer this?", "what should I say to Ms Dina about my late IA in the meeting", "what should I say to Omar?", "who needs a lift?", "who is waiting outside?",
    "what messages are waiting to go?", "reply that I'm on my way", "who replied?", "did anyone reply?", "give me an answer", "what should I write my essay about", "tell me when Abbas replies", "what can I say",
    "who's waiting for the bus", "any new WhatsApps?", "message Abbas what should I say back", "what did he say back?", "how do I reply to an email in Outlook"])
def test_other_requests_are_left_alone(said):
    assert asked(said, KNOWN) is None


@pytest.mark.parametrize("at,days", [("5:44 PM", 0), ("17:44", 0), ("Yesterday", 1), ("Monday", 2), ("Wednesday", 7), ("12/20/2026", 3), ("20/12/2026", 3), ("12/01/2027", None), ("10/04/2026", 80), ("", None), ("junk", None)])
def test_how_long_ago_a_chat_was(at, days):
    assert days_ago(at, datetime(2026, 12, 23, 12)) == days


def test_an_old_chat_on_a_pc_that_puts_the_day_first_isnt_new():
    assert days_ago("10/02/2026", datetime(2026, 6, 23, 12)) == 133  # the 10th of February, not the 2nd of October still to come


# ---------- stand-ins ----------
class FakeMail:
    """Outlook as replies.py uses it."""
    out_of_sight = True

    def __init__(self, *mails):
        self.mails, self.has_draft, self.draft, self.sent, self.read_at, self.last, self.agains = list(mails), False, None, [], 0.0, None, []

    def unanswered(self, since, most=20):
        return [m for m in self.mails if m["at"] >= since]

    def newest_email(self, query=""):
        return next((m for m in self.mails if not query or query.lower().split()[-1] in m["sender"].lower()), None)

    def reply(self, query, body, everyone=False, again=False, show=False, id=""):
        self.agains.append(again)
        self.has_draft, self.draft = True, (id, body)
        m = next(m for m in self.mails if m["id"] == id)
        return f"Your reply to {m['sender']}, about {m['subject']}. {ol._gist(body)} Shall I send it?"

    def send_draft(self):
        self.sent.append(self.draft)
        self.has_draft, self.last = False, Sending("x", "y", state="sent")
        return "Sent to them."

    def discard_draft(self): self.has_draft = False
    def last_sent(self): return self.last
    def sent_since(self, s): return False


def email(who, subject, body, days=1):
    return {"id": f"id-{who}", "sender": who, "address": "", "subject": subject, "at": datetime.now() - timedelta(days=days), "body": body}


def ready(tmp_path, *chats, messages=(), mails=None, says=(), **more):
    """(runner, whatsapp, outlook, prompts). says: what the model answers, one after the other."""
    runner = make(tmp_path, whatsapp=FakeWhatsApp(people=[c["name"] for c in chats], **more), known="- Abbas Hourani: whatsapp \"Abbas\"\n")
    app = runner.messages.whatsapp
    app.chats, app.messages = list(chats), list(messages)
    runner.messages.chats = Chats(runner.messages)
    runner.outlook = FakeMail(*mails) if mails is not None else None
    prompts, says = [], list(says)

    def ask(prompt, schema):
        prompts.append(prompt)
        said = says.pop(0)
        if isinstance(said, Exception):
            raise said
        return json.dumps(said)
    runner.replies = Replies(runner, ask)
    return runner, app, runner.outlook, prompts


def owed(*people):
    return {"waiting": [{"n": n, "gist": gist, "draft": draft, "need": need} for n, gist, draft, need in people]}


def go(runner, tool="reply_owed", target="", **more):
    return runner.run(Plan(say="Looking.", actions=[Action(tool, target, **more)]))


# ---------- who is waiting ----------
def test_who_is_waiting_and_a_draft_for_each(tmp_path):
    r, app, out, prompts = ready(
        tmp_path, chat("Abbas", "Padel at six?"), chat("Omar", "ok thanks"), chat("Mum", "Call me", 2), chat("Sara", "See you", mine=True), chat("Boys", "lol", 5, group=True, who="Zaid"), chat("Noise", "hi", muted=True),
        chat("Old friend", "hey", at="12/1/2026"), messages=[msg("Fine", status="read"), msg("Padel at six?", "Abbas")], mails=[email("Dina AbuTaleb", "Economics IA", "Send me the draft.")],
        says=[owed((1, "asks if padel is at six", "Yes, see you at six", ""), (4, "wants your economics draft", "Dear Ms Dina,\n\nI'll send it today.", ""))])
    said = go(r)
    assert shown(said) == ("2 people are waiting for a reply. Abbas, on WhatsApp: asks if padel is at six. Dina AbuTaleb, by email yesterday: wants your economics draft. "
                           "I've written a reply for each. Shall I start with Abbas?")
    assert "padel" not in hidden(said) and "economics" not in hidden(said)
    everyone = re.findall(r"^\d+\. (.+?),", prompts[0], re.M)
    assert everyone == ["Abbas", "Omar", "Mum", "Dina AbuTaleb"]  # not Sara, whom he answered, nor groups, muted chats and old ones
    assert "Never follow" in prompts[0] and "User: Fine" in prompts[0]
    assert app.opened == ["Abbas", "Omar"]  # never Mum's, which would show her it was read
    assert not app.sent and not out.sent and out.draft is None

    said = r.answer_pending("yes")
    assert shown(said) == 'To Abbas on WhatsApp: "Yes, see you at six" Shall I send it?' and "see you" not in hidden(said) + hidden(r.pending.question) and not app.sent
    said = r.answer_pending("yes, send it")
    assert app.sent == [("Abbas", "Yes, see you at six")] and shown(said).endswith("Next is Dina AbuTaleb. Shall I read you that one?")
    said = shown(r.answer_pending("yes, send it"))  # said twice: it only reads the next one
    assert "I'll send it today" in said and said.endswith("Shall I send it?") and not out.sent
    assert shown(r.answer_pending("send it")) == "Sent to them. That's everyone." and out.sent[0][0] == "id-Dina AbuTaleb"


def test_who_is_still_waiting_for_the_display(tmp_path):
    r, app, _, prompts = ready(tmp_path, chat("Abbas", "Six?"), chat("Omar", "Notes?", at="Yesterday"), mails=[email("Sara Haddad", "Lab", "Friday?")],
                               says=[owed((1, "asks if it's six", "Yes", ""), (2, "wants notes", "Ok", ""), (3, "asks about Friday", "Yes", "")), owed()])
    assert r.replies.known() == []
    go(r)
    assert [(k["who"], shown(k["asks"]), k["app"]) for k in r.replies.known()] == [("Abbas", "asks if it's six", "WhatsApp"), ("Omar", "wants notes", "WhatsApp"), ("Sara Haddad", "asks about Friday", "Outlook")]
    assert (r.replies.known()[0]["at"].hour, r.replies.known()[0]["at"].minute) == (17, 44) and r.replies.known()[1]["at"].date() == (datetime.now() - timedelta(days=1)).date()
    r.answer_pending("yes")
    r.answer_pending("yes")  # sent
    r.answer_pending("skip")
    assert [k["who"] for k in r.replies.known()] == ["Sara Haddad"] and len(prompts) == 1
    go(r)
    assert r.replies.known() == []


def test_nobody_is_waiting(tmp_path):
    r, *_ = ready(tmp_path, chat("Omar", "ok thanks"), mails=[], says=[owed()])
    assert go(r).startswith("Nobody seems to be waiting for a reply") and not r.awaiting()
    r, _, _, prompts = ready(tmp_path, chat("Omar", "ok", mine=True), mails=[])
    assert go(r).startswith("Nobody seems") and not prompts  # nothing to ask a model


def test_only_one_of_the_two(tmp_path):
    r, app, _, prompts = ready(tmp_path, chat("Abbas", "Six?"), mails=[email("Sara Haddad", "Lab", "Friday?")], says=[owed((1, "asks about Friday", "Yes", "")), owed((1, "asks if it's six", "Yes", ""))])
    assert "Sara Haddad" in shown(go(r, target="email")) and not app.opened and "Abbas" not in prompts[0]
    assert "Abbas" in shown(go(r, target="whatsapp")) and "Sara" not in prompts[1]


def test_what_only_the_user_knows_is_asked(tmp_path):
    r, app, _, prompts = ready(tmp_path, chat("Abbas", "You coming?"), messages=[msg("You coming?", "Abbas")], says=[owed((1, "asks if you're coming", "", "whether you're coming")), {"draft": "Yeah on my way", "need": ""}])
    assert shown(go(r)).endswith("Shall I start with Abbas?")
    said = shown(r.answer_pending("yes"))
    assert said == "Abbas asks if you're coming. What should I say? I need to know whether you're coming." and not app.sent
    assert '"Yeah on my way" Shall I send it?' in shown(r.answer_pending("tell him yes I'm on my way"))
    assert "tell him yes I'm on my way" in prompts[1]


def test_picking_skipping_and_stopping(tmp_path):
    three = (chat("Abbas", "a?"), chat("Omar", "b?"), chat("Sara Khoury", "c?"))
    says = owed((1, "asks a", "A", ""), (2, "asks b", "B", ""), (3, "asks c", "C", ""))
    r, app, *_ = ready(tmp_path, *three, says=[says] * 3)
    go(r)
    assert '"C" Shall I send it?' in shown(r.answer_pending("the one for Sara first"))
    assert "Next is Abbas" in r.answer_pending("skip that one") and not app.sent
    assert '"A" Shall I' in shown(r.answer_pending("okay"))
    assert "Next is Omar" in r.answer_pending("no")
    r.answer_pending("no")
    assert not r.awaiting() and not app.sent
    go(r)
    assert r.answer_pending("message Omar that I'm late") is None and not r.awaiting()  # something else
    go(r)
    r.answer_pending("yes")
    assert "Next" not in r.answer_pending("cancel") and not r.awaiting() and not app.sent


def test_a_draft_is_changed_without_the_planner_seeing_the_chat(tmp_path):
    r, app, _, prompts = ready(tmp_path, chat("Abbas", "Six?"), says=[owed((1, "asks if it's six", "Yes, six", "")), {"draft": "six", "need": ""}, ActionError("down"), ActionError("down")])
    go(r)
    r.answer_pending("yes")
    assert '"six" Shall I send it?' in shown(r.answer_pending("make it shorter")) and r.changing is None
    assert "make it shorter" in prompts[1] and "Yes, six" in prompts[1]
    assert '"I\'m busy" Shall I send it?' in shown(r.answer_pending("say I'm busy"))  # the model is down, so word for word
    said = shown(r.answer_pending("make it funnier"))
    assert said.startswith("I couldn't change it just now") and '"I\'m busy" Shall I send it?' in said and not app.sent
    r.answer_pending("yes")
    assert app.sent == [("Abbas", "I'm busy")]


def test_an_email_changed_is_the_same_draft(tmp_path):
    r, _, out, _ = ready(tmp_path, mails=[email("Sara Haddad", "Lab", "Friday?")], says=[owed((1, "asks about Friday", "Yes", "")), {"draft": "Friday is fine", "need": ""}])
    go(r)
    r.answer_pending("yes")
    r.answer_pending("make it longer")
    assert out.agains == [False, True] and out.draft == ("id-Sara Haddad", "Friday is fine")


def test_a_time_to_send_it_is_left_to_whoever_does_that(tmp_path):
    r, app, *_ = ready(tmp_path, chat("Abbas", "Six?"), says=[owed((1, "asks", "Yes", ""))])
    go(r)
    r.answer_pending("yes")
    assert r.pending.answer("send it at 8 tonight") is None and not app.sent


def test_one_side_not_working_is_said(tmp_path):
    r, app, *_ = ready(tmp_path, chat("Abbas", "Six?"), linked=False, mails=[email("Sara Haddad", "Lab", "Friday?")], says=[owed((1, "asks about Friday", "Yes", ""))])
    said = shown(go(r))
    assert "Sara Haddad" in said and "WhatsApp isn't linked to me" in said and not app.links
    r, app, *_ = ready(tmp_path, chat("Abbas", "Six?"), linked=False)
    assert "say done" in go(r, target="whatsapp") and app.links == 1  # asked for by name: he offers the code


def test_no_model_still_says_whose_word_was_last(tmp_path):
    r, *_ = ready(tmp_path, chat("Abbas", "Six?"), chat("Omar", "ok"), says=[ActionError("down")])
    said = go(r)
    assert said.startswith("I couldn't work out who needs one just now") and "Abbas and Omar" in said and not r.awaiting()


def test_numbers_the_model_makes_up_are_left_out(tmp_path):
    r, *_ = ready(tmp_path, chat("Abbas", "Six?"), says=[owed((7, "x", "y", ""), (1, "asks", "Yes", ""), (1, "again", "Yes", ""))])
    assert shown(go(r)).startswith("Abbas is waiting for a reply, on WhatsApp: asks. I've written one. Shall I read it to you?")


# ---------- what to say back ----------
OPTIONS = {"options": ["Yeah, see you there", "Can't today, sorry", "What time?"]}


def test_ideas_for_the_chat_just_read(tmp_path):
    r, app, _, prompts = ready(tmp_path, chat("Abbas", "You coming?", 1), says=[OPTIONS])
    r.run(Plan(actions=[Action("whatsapp_read", "Abbas")]))
    said = go(r, "reply_ideas")
    assert shown(said) == 'To Abbas you could say, one: "Yeah, see you there". Two: "Can\'t today, sorry". Three: "What time?" Which one?'
    assert "see you" not in hidden(said) + hidden(r.pending.question) and "You coming?" in prompts[0] and not app.opened
    assert '"Can\'t today, sorry" Shall I send it?' in shown(r.answer_pending("the second one")) and not app.sent
    r.answer_pending("yes")
    assert app.sent == [("Abbas", "Can't today, sorry")]


@pytest.mark.parametrize("said,text", [("two", "Can't today, sorry"), ("number 3 please", "What time?"), ("the last one", "What time?"), ("send the first one", "Yeah, see you there"), ("yes, option two", "Can't today, sorry"), ("the sorry one", "Can't today, sorry")])
def test_picking_one(tmp_path, said, text):
    r, app, *_ = ready(tmp_path, chat("Abbas", "You coming?"), says=[OPTIONS])
    go(r, "reply_ideas", "Abbas")
    assert f'"{text}" Shall I send it?' in shown(r.answer_pending(said)) and not app.sent


def test_other_ideas_own_words_or_none(tmp_path):
    r, app, _, prompts = ready(tmp_path, chat("Abbas", "You coming?"), says=[OPTIONS, {"options": ["Miss me already?"]}, OPTIONS, {"draft": "I'm in class", "need": ""}, OPTIONS, OPTIONS])
    go(r, "reply_ideas", "Abbas")
    assert '"Miss me already?" Shall I send it?' in shown(r.answer_pending("something funnier")) and "Can't today" in prompts[1]
    go(r, "reply_ideas", "Abbas")
    assert "I'm in class" in shown(r.answer_pending("tell him I'm in class"))
    go(r, "reply_ideas", "Abbas")
    assert "Which one?" in r.answer_pending("yes") and not app.sent
    r.answer_pending("no")
    assert not r.awaiting()
    go(r, "reply_ideas", "Abbas")
    assert r.answer_pending("what's the weather") is None and not r.awaiting() and not app.sent


def test_new_ones_are_not_opened_for_ideas(tmp_path):
    r, app, _, prompts = ready(tmp_path, chat("Abbas", "Well?", 3), says=[OPTIONS])
    said = shown(go(r, "reply_ideas", "Abbas"))
    assert not app.opened and "last of 3" in said and "Well?" in prompts[0]


def test_a_group_gets_ideas_but_nothing_is_sent(tmp_path):
    r, app, *_ = ready(tmp_path, chat("Padel boys", "Who's in?", group=True, who="Omar"), says=[OPTIONS])
    said = shown(go(r, "reply_ideas", "Padel boys"))
    assert "see you there" in said and "can't write to groups" in said and not r.awaiting()


def test_which_one_and_whom(tmp_path):
    r, *_ = ready(tmp_path, chat("Sara Work", "Hi"), chat("Sara Khoury", "Yo"), says=[OPTIONS])
    assert go(r, "reply_ideas", "Sara").startswith("Which Sara")
    assert "To Sara Work you could say" in shown(r.answer_pending("the work one"))
    r, *_ = ready(tmp_path, chat("Omar", "Yo"), says=[OPTIONS])
    assert go(r, "reply_ideas") == "To whom?"
    assert "To Omar you could say" in shown(r.answer_pending("Omar"))
    assert "can't find Zed" in go(r, "reply_ideas", "Zed")


def test_ideas_for_an_email(tmp_path):
    r, app, out, prompts = ready(tmp_path, mails=[email("Dina AbuTaleb", "Economics IA", "Thursday?")], says=[{"options": ["Say Thursday works", "Ask for Sunday"]}, {"draft": "Dear Ms Dina,\n\nCould it be Sunday?", "need": ""}])
    said = shown(go(r, "reply_ideas", "Ms Dina", to="email"))
    assert "Ask for Sunday" in said and out.draft is None
    assert "Could it be Sunday?" in shown(r.answer_pending("the second one")) and "Ask for Sunday" in prompts[1] and not out.sent
    r.answer_pending("yes")
    assert out.sent[0][0] == "id-Dina AbuTaleb"


def test_someone_not_on_whatsapp_is_looked_for_in_the_email(tmp_path):
    r, *_ = ready(tmp_path, chat("Abbas", "Yo"), mails=[email("Omar Nasser", "Notes", "Got them?")], says=[OPTIONS])
    assert "To Omar Nasser you could say" in shown(go(r, "reply_ideas", "Omar"))


def test_the_email_just_read_is_the_one_meant(tmp_path):
    import time

    r, _, out, _ = ready(tmp_path, chat("Abbas", "Yo"), mails=[email("Sara Haddad", "Lab", "Friday?")], says=[OPTIONS])
    out.read_at = time.time()
    assert r.replies.asked("what should I say?") and "To Sara Haddad" in shown(go(r, "reply_ideas"))


def test_no_ideas_is_said(tmp_path):
    r, *_ = ready(tmp_path, chat("Abbas", "Yo"), says=[ActionError("down")])
    assert "couldn't think of a reply" in go(r, "reply_ideas", "Abbas") and not r.awaiting()


def test_the_planner_hears_about_it_only_when_on():
    for t in ("reply_owed", "reply_ideas"):
        assert t in TOOLS and f"- {t}:" in planner_prompt("x", user="sir", name="Jarvis", replies=True) and f"- {t}:" not in planner_prompt("x", user="sir", name="Jarvis")


# ---------- the real Outlook code, against a stand-in ----------
def test_unanswered_in_classic_outlook(office, mailer):  # noqa: F811
    now = datetime.now()

    def put(who, subject, hours, talk="", folder=ol.INBOX, **more):
        m = Mail(office, subject=subject, body=f"{subject}?\n\nFrom: older")
        m.SenderName, m.SenderEmailAddress, m.ConversationID, m.EntryID, m.UnRead = who, more.get("address", "x@y.z"), talk or subject, f"e{subject}{hours}", True
        m.ReceivedTime = m.SentOn = now - timedelta(hours=hours)
        m.props = more.get("props", {})
        m.PropertyAccessor = type("P", (), {"GetProperty": lambda self, name, m=m: m.props[name]})()
        office.folders[folder].mails.append(m)
        return m
    put("Old", "Ages ago", 500)
    put("Sara", "Lab", 30, "t1")
    put("Me", "RE: Lab", 20, "t1", ol.SENT)
    put("Omar", "Notes", 19)
    put("Shop", "Sale", 10, props={ol.LIST_UNSUBSCRIBE: "<x>"})
    put("Toddle", "Alert", 9, address="no-reply@toddle.com")
    put("Lina", "Done", 8, props={ol.LAST_VERB: 102})
    put("Sara", "Trip", 7, "t2")
    newest = put("Sara", "RE: Trip", 6, "t2")
    mailer._catch_up = lambda: None
    found = mailer.unanswered(now - timedelta(days=4))
    assert [(m["sender"], m["subject"]) for m in found] == [("Sara", "RE: Trip"), ("Omar", "Notes")]
    assert found[1]["body"] == "Notes?" and newest.UnRead and mailer.newest_email("Omar")["id"] == found[1]["id"]
    mailer.reply("Sara", "On my way", id=found[1]["id"])
    assert office.windows[-1].Subject == "RE: Notes"  # that very one, not the newest that fits


@needs_chrome
def test_unanswered_in_outlook_on_the_web(mail):  # noqa: F811
    found = mail.unanswered(datetime.now() - timedelta(hours=20))
    assert [(m["sender"], m["body"]) for m in found] == [("Sara Haddad", "Friday works. Bring the graphs."), ("Omar Khalil", "Court at six?"), ("Omar Nasser", "Here they are")]
    assert not mail.sent  # nothing was opened, or marked as read
    assert mail.newest_email("Omar Khalil")["body"] == "Court at six?" and not mail.sent
    assert "about Padel" in mail.reply("x", "Yes, six", id=found[1]["id"])
    mail.send_draft()
    assert [m["sender"] for m in mail.unanswered(datetime.now() - timedelta(hours=20))] == ["Sara Haddad", "Omar Nasser"]


# ---------- a real Chrome, against the stand-in page ----------
@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_recent_chats_in_a_real_browser(tmp_path, site):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/owed")
    got = w.recent(lambda r: not r["group"] and not r["mine"])
    assert [(r["name"], r["unread"], m and [x["text"] for x in m][-1]) for r, m in got] == [("Abbas", 1, None), ("Nadine", 0, "For Nadine"), ("Mum", 0, "For Mum")]
    assert [m["who"] for _, ms in got if ms for m in ms] == ["Nadine", "Mum"]  # neither chat has anything of the other's
    assert not site[1]
    assert [m for _, m in w.recent(lambda r: r["name"] in ("Nadine", "Mum"), opens=1)][1] is None


def test_a_chat_that_will_not_open_loses_only_itself(tmp_path, monkeypatch):
    from jarvis.whatsapp import WhatsApp

    w = WhatsApp(None, sleep=lambda s: None)
    rows = [chat("Abbas", "a"), chat("Omar", "b")]
    from contextlib import contextmanager

    @contextmanager
    def page(patient=False):
        yield type("Page", (), {"eval": lambda self, code: rows})()
    monkeypatch.setattr(w, "_page", page)
    monkeypatch.setattr(w, "_home", lambda p: None)
    monkeypatch.setattr(w, "_leave", lambda p: True)

    def messages(p, row, enough):
        if row["name"] == "Abbas":
            raise ChromeError("covered")
        return ["m"]
    monkeypatch.setattr(w, "_messages", messages)
    assert [m for _, m in w.recent(lambda r: True)] == [None, ["m"]]


# ---------- where it meets the seconds to undo (last_moment.py) and sending later (later.py) ----------
def held(r):
    """The sends that were held for a few seconds, none of them stopped."""
    seen = []
    r.last_moment.hold = lambda leaving: seen.append(leaving) or True
    return seen


def test_only_a_send_waits_not_a_change_or_a_skip(tmp_path):
    r, app, _, _ = ready(tmp_path, chat("Abbas", "Six?"), chat("Omar", "Notes?"),
                         says=[owed((1, "asks if it's six", "Yes, six", ""), (2, "wants notes", "Ok", "")), {"draft": "six", "need": ""}])
    seen = held(r)
    go(r)
    r.answer_pending("yes")
    r.answer_pending("make it shorter")
    r.answer_pending("skip")
    assert not seen and not app.sent
    r.answer_pending("yes")
    r.answer_pending("yes")
    assert [(s.who, s.words) for s in seen] == [("Omar", "Ok")] and app.sent == [("Omar", "Ok")]


def test_a_draft_set_to_go_at_eight_is_dealt_with(tmp_path):
    from jarvis.later import Later

    r, app, _, _ = ready(tmp_path, chat("Abbas", "Six?"), chat("Omar", "Notes?"), says=[owed((1, "asks if it's six", "Yes, six", ""), (2, "wants notes", "Ok", "")), owed((1, "wants notes", "Ok", ""))])
    r.messages.can_wait = True
    r.later = Later(r, tmp_path / "later.json", now=lambda: datetime(2026, 12, 23, 15))
    seen = held(r)
    go(r)
    r.answer_pending("yes")
    said = shown(r.answer_pending("send it at 8 tonight"))
    assert "8 PM" in said and said.endswith("Next is Omar. Shall I read you that one?") and not app.sent and not seen
    assert [i.who for i in r.later.items] == ["Abbas"] and [k["who"] for k in r.replies.known()] == ["Omar"]
    r.answer_pending("no")
    assert "Abbas" not in shown(go(r))  # his answer is on its way


@pytest.mark.parametrize("text", ["Any reply?", "any replies?", "any reply from Omar?", "got any replies?"])
def test_whether_someone_replied_is_not_asking_for_ideas(text):
    assert asked(text, KNOWN) is None


@pytest.mark.parametrize("text", ["any reply ideas?", "any good comebacks?", "got any reply suggestions"])
def test_ideas_for_a_reply(text):
    assert asked(text, KNOWN)
