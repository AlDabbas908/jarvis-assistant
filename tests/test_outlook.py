"""Outlook itself, against a stand-in for its COM interface that can close, stall and hold mail back."""
import json
import re
import sys
import types
from datetime import datetime

import pytest

from jarvis.actions import Action, ActionError, ActionRunner, Plan
from jarvis.actions import outlook as ol
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.router import decide_locally
from jarvis.services import Answer


class Coll:
    def __init__(self, items): self.all = items
    @property
    def Count(self): return len(self.all)
    def Item(self, i): return self.all[i - 1]
    def Sort(self, *a): self.all = self.all[::-1]
    def Add(self, x): self.all.append(x)

    def Restrict(self, test):
        exact = re.search(r"subject\" = '(.*)'$", test)
        if exact:
            return Coll([m for m in self.all if m.Subject == exact.group(1).replace("''", "'")])
        words = re.findall(r"LIKE '%(.*?)%'", test)
        fields = ("SenderName", "Subject") if "fromname" in test else ("To", "Subject")
        return Coll([m for m in self.all if any(words[0].lower() in getattr(m, f).lower() for f in fields)])


class Table:
    def __init__(self, rows):
        self.rows, self.Columns = list(rows), types.SimpleNamespace(Add=lambda name: None)
    @property
    def EndOfTable(self): return not self.rows
    def GetNextRow(self):
        m = self.rows.pop(0)
        return types.SimpleNamespace(Item=lambda name: getattr(m, name))


class Folders(Coll):
    """The folders in a folder."""
    def __init__(self, office): self.office, self.all = office, []
    def Add(self, name):
        f = self.office.folders[len(self.office.folders) + 100] = Folder(self.office, len(self.office.folders) + 100)
        f.Name = name
        self.all.append(f)
        return f


def address(name):
    return f"{name.lower().replace(' ', '.')}@school.edu"


class Folder:
    def __init__(self, office, which):
        self.office, self.which, self.mails, self.EntryID, self.StoreID = office, which, [], f"f{which}", "store"
        self.Name, self.Folders, self.Parent = "", Folders(office), types.SimpleNamespace(Folders=Coll([self]))
    @property
    def Items(self):
        assert self.which != ol.OUTBOX, "opening Outbox items can stop them being sent"
        return Coll(list(self.mails))
    def GetTable(self, test):
        exact = re.search(r"subject\" = '(.*)'$", test)
        if exact:
            return Table(m for m in self.mails if m.Subject == exact.group(1).replace("''", "'"))
        return Table(Coll(self.mails).Restrict(test).all if "LIKE" in test else self.mails)
    def GetExplorer(self):
        return types.SimpleNamespace(Display=lambda: self.office.explorers.append(1), WindowState=0)


class People:
    def __init__(self, names): self.names, self.Add = names, names.append
    @property
    def Count(self): return len(self.names)
    def Item(self, i): return types.SimpleNamespace(Resolved=True, Name=self.names[i - 1], Address=address(self.names[i - 1]))
    def Remove(self, i): del self.names[i - 1]
    def ResolveAll(self): pass


class Mail:
    Class, BodyFormat, SendUsingAccount, SaveSentMessageFolder, SenderName = 43, 1, None, None, ""

    def __init__(self, office, to="", subject="", body=""):
        self.office, self.Subject, self.Body, self.Sent, self.EntryID = office, subject, body, False, ""
        self.names = [to] if to else []
        self.Recipients = People(self.names)
        self.SentOn = self.ReceivedTime = datetime.now()
    @property
    def To(self): return "; ".join(self.names)
    @property
    def GetInspector(self): return types.SimpleNamespace(CurrentItem=self, Caption=f"{self.Subject} - Message")
    def Reply(self): return Mail(self.office, self.SenderName, f"RE: {self.Subject}", f"> {self.Body}")
    def ReplyAll(self):
        r = self.Reply()
        r.names += self.names
        return r
    def Save(self):
        drafts = self.office.folders[ol.DRAFTS].mails
        if self not in drafts:
            self.EntryID = f"id{self.office.next_id()}"
            drafts.append(self)
    @property
    def Parent(self):
        f = next((f for f in self.office.folders.values() if self in f.mails), None)
        return types.SimpleNamespace(StoreID="store", EntryID=f and f.EntryID, Store=types.SimpleNamespace(GetDefaultFolder=self.office.folders.__getitem__))
    def Move(self, to):
        self.leave()
        self.EntryID = f"id{self.office.next_id()}"
        to.mails.append(self)
        return self
    def Delete(self): self.leave(); self.Close(1)
    def Close(self, how):
        if self in self.office.windows: self.office.windows.remove(self)
    def leave(self):
        for f in self.office.folders.values():
            if self in f.mails: f.mails.remove(self)
    def Display(self, modal):
        if self not in self.office.windows:
            self.office.windows.append(self)
    def Send(self):
        if self.office.refuses:
            raise RuntimeError("blocked")
        self.leave()
        self.Sent, self.EntryID = True, f"id{self.office.next_id()}"
        seen = self in self.office.windows
        if seen:
            self.office.windows.remove(self)
        if self.office.delivers:
            self.office.folders[self.office.delivers].mails.append(self)
        if seen and not self.office.explorers:
            self.office.open = False  # the last window has gone, so Outlook closes


class Office:
    """Everything that outlives one run of Outlook."""
    def __init__(self):
        self.folders = {w: Folder(self, w) for w in (4, 5, 6, 16)}
        self.windows, self.explorers, self.open, self.starts, self.ids = [], [], False, 0, 0
        self.delivers, self.refuses = ol.SENT, False
        self.pushes = False  # whether Send/Receive empties the Outbox
    def push(self):
        if self.pushes:
            self.folders[ol.SENT].mails += self.folders[ol.OUTBOX].mails
            self.folders[ol.OUTBOX].mails.clear()
    def next_id(self): self.ids += 1; return self.ids
    def start(self, name):
        if not self.open:
            self.open, self.starts, self.explorers, self.windows = True, self.starts + 1, [], []
        return App(self, self.starts)
    def active(self, name):
        if not self.open:
            raise OSError("Operation unavailable")
        return App(self, self.starts)


class App:
    def __init__(self, office, run): self.office, self.run = office, run
    def __getattr__(self, name):  # like pywin32: a dead connection is an AttributeError
        o = self.office
        if not o.open or o.starts != self.run:
            raise AttributeError(f"Outlook.Application.{name}")
        return {"GetNamespace": lambda _: types.SimpleNamespace(ExchangeConnectionMode=700,
                    GetDefaultFolder=o.folders.__getitem__, SendAndReceive=lambda show: o.push(),
                    GetItemFromID=lambda i, store=None: next(m for f in o.folders.values() for m in f.mails if m.EntryID == i),
                    GetFolderFromID=lambda i, store: o.folders[int(i[1:])]),
                "CreateItem": lambda kind: Mail(o),
                "Explorers": Coll(o.explorers),
                "ActiveInspector": lambda: types.SimpleNamespace(CurrentItem=o.windows[-1]) if o.windows else None,
                "Inspectors": Coll([m.GetInspector for m in o.windows])}[name]


@pytest.fixture
def office(monkeypatch):
    o = Office()
    client = types.ModuleType("win32com.client")
    client.Dispatch, client.GetActiveObject = o.start, o.active
    package = types.ModuleType("win32com")
    package.client = client
    monkeypatch.setitem(sys.modules, "win32com", package)
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setattr(ol, "IS_WINDOWS", True)
    monkeypatch.setattr(ol, "_com_init", lambda: None)
    monkeypatch.setattr(ol, "_has_window", lambda: o.open and bool(o.windows or o.explorers))
    monkeypatch.setattr(ol, "_setup_problem", lambda: None)
    monkeypatch.setattr(ol.time, "sleep", lambda s: None)
    return o


@pytest.fixture
def mailer(office):
    """One that opens each email in a window. Writing them out of sight is in test_background.py."""
    m = ol.Outlook(show=True)
    m.sent_check_seconds = 0.02
    return m


def draft(mailer):
    return mailer.draft("Abbas Hourani", "Well done", "Hi Abbas")


def test_sent_is_only_said_once_it_is_in_sent_items(office, mailer):
    draft(mailer)
    assert mailer.send_draft() == "Sent to Abbas Hourani."
    assert [m.Subject for m in office.folders[ol.SENT].mails] == ["Well done"]
    assert "already gone" in mailer.email_status()


@pytest.mark.parametrize("where, words", [(ol.OUTBOX, "in the Outbox but hasn't left"), (None, "can't confirm it went")])
def test_an_email_that_has_not_left_is_not_called_sent(office, mailer, where, words):
    office.delivers = where
    draft(mailer)
    said = mailer.send_draft()
    assert words in said and not said.startswith("Sent")
    if where:  # it leaves later
        office.folders[ol.SENT].mails.append(office.folders[ol.OUTBOX].mails.pop())
        assert "already gone" in mailer.email_status()


def test_an_older_email_with_the_same_subject_is_not_proof(office, mailer):
    old = Mail(office, "Abbas Hourani", "Well done")
    old.EntryID = "old"
    office.folders[ol.SENT].mails.append(old)
    office.delivers = None
    draft(mailer)
    assert "can't confirm" in mailer.send_draft()


def test_outlook_keeps_a_window_so_it_does_not_close_on_sending(office, mailer):
    draft(mailer)
    assert office.explorers
    mailer.send_draft()
    assert office.open


def test_outlook_closing_does_not_break_the_next_request(office, mailer):
    draft(mailer)
    mailer.send_draft()
    office.open = False
    assert "In Sent Items: to Abbas Hourani, about Well done" in mailer.search("Abbas Hourani")
    assert office.starts == 2


def test_outlook_closing_halfway_is_said_plainly(office, mailer):
    def dies():
        office.open = False
        raise AttributeError("Outlook.Application.GetNamespace")
    mailer.unread()
    with pytest.raises(ActionError, match="can't get through to Outlook"):
        mailer._call(dies)


def test_search_looks_everywhere_or_where_it_is_told(office, mailer):
    office.folders[ol.OUTBOX].mails.append(Mail(office, "Abbas Hourani", "Waiting"))
    office.folders[ol.DRAFTS].mails.append(Mail(office, "Abbas Hourani", "Half done"))
    said = mailer.search("Abbas")
    assert "In the Outbox: to Abbas Hourani, about Waiting." in said and "In Drafts: to Abbas Hourani" in said
    assert mailer.search("Abbas", 5, "sent") == "I found no emails matching Abbas in Sent Items."


def test_an_invitation_on_top_does_not_hide_the_email_under_it(office, mailer):
    email, invitation = Mail(office, "Me", "Lunch", "Free Thursday?"), Mail(office, "Me", "Lunch meeting")
    email.SenderName = invitation.SenderName = "Sara Haddad"
    invitation.Class = 53
    office.folders[ol.INBOX].mails += [email, invitation]
    assert "Free Thursday?" in mailer.read("Sara") and mailer.reply("Sara", "Yes").startswith("Your reply to Sara Haddad")


def test_a_name_inside_another_is_not_taken_for_it(office, mailer):
    for who, subject in (("Ali Nasser", "Padel"), ("Khalil Odeh", "Notes"), ("Samantha Reed", "Labs")):
        m = Mail(office, "Me", subject)
        m.SenderName = who
        office.folders[ol.INBOX].mails.append(m)
    assert mailer.reply("Ali", "Yes").startswith("Your reply to Ali Nasser")
    assert mailer.reply("Khalil", "Yes").startswith("Your reply to Khalil Odeh")
    assert mailer.reply("Sam", "Yes").startswith("Your reply to Samantha Reed")  # nobody else fits
    assert mailer.reply("lab", "Yes").startswith("Your reply to Samantha Reed")


def test_a_refused_send_leaves_the_email_to_try_again(office, mailer):
    office.refuses = True
    draft(mailer)
    with pytest.raises(ActionError, match="wouldn't send it"):
        mailer.send_draft()
    office.refuses = False
    assert mailer.open_draft()["subject"] == "Well done" and mailer.send_draft() == "Sent to Abbas Hourani."


def test_looking_for_a_draft_never_starts_outlook(office, mailer):
    assert mailer.open_draft() is None and office.starts == 0


def brain_with(mailer, plan=None):
    ask = lambda prompt, **kw: json.dumps(plan or {"say": "", "actions": []})
    return Brain(load_config(), ask=ask, actions=ActionRunner(object(), mailer, settle_seconds=0))


def test_saying_send_it_twice_sends_once_and_says_so(office, mailer):
    b = brain_with(mailer)
    b.actions.run(Plan(actions=[Action("email_draft", to="Abbas Hourani", subject="Well done", text="Hi Abbas")]))
    assert b.instant("Go ahead and send it.").text == "Sent to Abbas Hourani."
    assert "already gone" in b.instant("Go ahead and send it.").text
    assert len(office.folders[ol.SENT].mails) == 1
    assert "It was seen in Sent Items" in b.build_prompt("what happened to the email?")


def test_send_it_long_after_the_question_asks_about_the_open_email(office, mailer):
    b = brain_with(mailer)
    b.actions.run(Plan(actions=[Action("email_draft", to="Abbas Hourani", subject="Well done", text="Hi Abbas")]))
    b.actions.pending.expires = 0
    said = b.instant("send it").text
    assert "Abbas Hourani" in said and said.endswith("Shall I send it?") and not office.folders[ol.SENT].mails
    assert b.instant("yes").text == "Sent to Abbas Hourani."


def test_an_email_the_user_wrote_is_sent_only_after_a_yes(office, mailer):
    office.start("")
    office.windows.append(Mail(office, "Sara", "Lunch"))
    r = ActionRunner(object(), mailer)
    said = r.run(Plan("Sent.", [Action("email_send")]))
    assert said == "The email to Sara, subject Lunch is open and not sent. Shall I send it?"
    assert not office.folders[ol.SENT].mails
    assert r.answer_pending("yes") == "Sent to Sara."


def test_send_it_with_no_email_is_left_to_the_model(office, mailer):
    assert brain_with(mailer).instant("send it") is None


def test_the_plan_line_never_claims_what_outlook_did_not_say(office, mailer):
    office.delivers = ol.OUTBOX
    draft(mailer); mailer.send_draft()
    said = ActionRunner(object(), mailer).run(Plan("It was sent, sir.", [Action("email_status")]))
    assert "hasn't left yet" in said and "It was sent" not in said


@pytest.mark.parametrize("said", ["did that email send?", "what happened to the email again?", "check whether the email went"])
def test_asking_whether_it_went_is_looked_up(said):
    assert decide_locally(said, load_config()).route == "pc"


# ---------- changing an email just written ----------
def redrafting(mailer, *texts, router="chat"):
    """A Brain with an open email to Abbas about "CHAD". texts: the bodies the planner writes next."""
    texts, prompts = list(texts), []

    def ask(prompt, **kw):
        if "request router" in prompt:
            return json.dumps({"route": router, "reason": ""})
        prompts.append(prompt)
        return json.dumps({"say": "Done.", "actions": [dict(tool="email_draft", target="open", to="Abbas Hourani",
                                                            subject="Well done", text=texts.pop(0), count=0)]})
    b = Brain(load_config(), ask=ask, actions=ActionRunner(object(), mailer, settle_seconds=0))
    b.services.ask = lambda route, chosen, prompt, **kw: Answer(ask(prompt), route)
    b.actions.run(Plan(actions=[Action("email_draft", to="Abbas Hourani", subject="Well done", text="A 7 in Chemistry at CHAD")]))
    return b, prompts


def say(b, text):
    r = b.instant(text)
    return r if r else b.answer(text, b.route(text))


@pytest.mark.parametrize("said", [
    "I meant Chemistry HL as in higher level but...",  # these three are from the user's log
    "No, it currently says Hadd, I meant H-L",
    "Alright, could you redraft it? Why do I have to say that to you?",
    "change it to say Chemistry HL", "make it shorter", "Actually, add that I'm proud of him",
])
def test_a_follow_up_rewrites_the_open_email(office, mailer, said):
    b, prompts = redrafting(mailer, "A 7 in Chemistry HL")
    assert say(b, said).text.endswith("Shall I send it?")
    assert "Chemistry at CHAD" in prompts[-1]
    assert len(office.windows) == 1 and "Chemistry HL" in office.windows[0].Body
    assert office.windows[0].To == "Abbas Hourani" and not office.folders[ol.SENT].mails
    assert b.instant("send it").text == "Sent to Abbas Hourani."


def test_a_correction_after_other_talk_or_a_no_still_works(office, mailer):
    b, _ = redrafting(mailer, "HL one", "HL two")
    b.instant("what time is it")
    say(b, "I meant Chemistry HL")
    assert "left it" in b.instant("no").text
    say(b, "redraft it")
    assert len(office.windows) == 1 and "HL two" in office.windows[0].Body


def test_a_change_keeps_what_the_user_typed_into_the_email(office, mailer):
    b, prompts = redrafting(mailer, "x")
    office.windows[0].Body = "My own words"
    say(b, "make it shorter")
    assert "My own words" in prompts[-1]


def test_a_correction_after_sending_is_a_new_email(office, mailer):
    b, prompts = redrafting(mailer, "A 7 in Chemistry HL")
    b.instant("send it")
    said = say(b, "I meant Chemistry HL").text
    assert "already gone" in said and said.endswith("Shall I send it?") and "has been sent already" in prompts[-1]
    assert len(office.folders[ol.SENT].mails) == 1
    assert not b.actions.draft_sent()  # the new one is open, not sent


def test_an_unusual_correction_is_left_to_the_router_with_the_email(office, mailer):
    b, _ = redrafting(mailer, "x", router="pc")
    said = "higher level not chad"
    assert b.instant(said) is None and b.local_route(said) is None
    assert b.route(said).route == "pc"
    assert b.local_route("what is the capital of Jordan").route == "chat"


@pytest.mark.parametrize("said", ["what time is it", "delete it", "set a reminder for five", "open spotify", "thanks Jarvis",
                                  "tell the Jarvis project to fix that", "add milk to my shopping list", "should I send it"])
def test_other_talk_is_not_a_change_to_the_email(said):
    from jarvis.actions.runner import quick_actions, revises
    assert quick_actions(said) or not revises(said)


def test_changing_a_reply_keeps_one_window_and_the_quoted_email(office, mailer):
    m = Mail(office, "Me", "Lunch", "Free Thursday?")
    m.SenderName, m.EntryID = "Sara", "in1"
    office.folders[ol.INBOX].mails.append(m)
    mailer.reply("Sara", "Yes")
    mailer.reply("Sara", "Yes, at one", False, True)
    assert len(office.windows) == 1 and office.windows[0].Body == "Yes, at one\n\n> Free Thursday?"


@pytest.mark.parametrize("show", [False, True])
def test_a_reply_to_everyone_becomes_one_to_the_sender_alone_when_told(office, show):
    mailer = ol.Outlook(show=show)
    mailer.sent_check_seconds = 0.02
    m = Mail(office, "The whole class", "Lunch", "Free Thursday?")
    m.SenderName, m.EntryID = "Sara", "in1"
    office.folders[ol.INBOX].mails.append(m)
    mailer.reply("Sara", "Yes", True)
    mailer.reply("Sara", "Yes", False, True)
    assert len(office.windows + office.folders[ol.DRAFTS].mails) == 1  # the one to everybody isn't left about
    mailer.send_draft()
    assert [s.To for s in office.folders[ol.SENT].mails] == ["Sara"]
    mailer.reply("Sara", "Yes")
    mailer.reply("Sara", "Yes", True, True)
    mailer.send_draft()
    assert office.folders[ol.SENT].mails[-1].To == "Sara; The whole class"


def test_asking_about_a_stuck_email_pushes_it_out(office, mailer):
    office.delivers = ol.OUTBOX
    draft(mailer)
    assert "hasn't left" in mailer.send_draft()
    office.pushes = True
    assert "already gone" in mailer.email_status()


def test_a_stuck_email_is_found_after_a_restart(office, mailer):
    office.folders[ol.OUTBOX].mails.append(Mail(office, "Abbas Hourani", "Waiting"))
    assert "to Abbas Hourani, about Waiting" in mailer.email_status()


def test_an_open_email_is_found_when_outlook_is_not_listed(office, mailer, monkeypatch):
    def unlisted(name): raise OSError("Operation unavailable")
    office.start("")
    office.windows.append(Mail(office, "Sara", "Lunch"))
    monkeypatch.setattr(sys.modules["win32com.client"], "GetActiveObject", unlisted)
    assert mailer.open_draft()["to"] == "Sara" and office.starts == 1


# ---------- what the user made of it (taste.py) ----------
def teachable(mailer, *texts):
    b, prompts = redrafting(mailer, *texts)
    from jarvis.taste import Tastes

    b.use_taste(Tastes(None, lambda *a, **k: "{}"))
    b.actions.taste.wrote("email", "Abbas Hourani", "A 7 in Chemistry at CHAD")
    return b, prompts


def test_what_the_user_changes_in_the_window_before_a_yes_is_learned_from(office, mailer):
    b, _ = teachable(mailer)
    office.windows[0].Body = "A 7 in Chemistry!"
    assert b.instant("send it").text == "Sent to Abbas Hourani."
    (w,) = b.taste.waiting
    assert (w["before"], w["after"], w["said"], w["who"]) == ("A 7 in Chemistry at CHAD", "A 7 in Chemistry!", "", "Abbas Hourani")


def test_an_email_that_went_as_he_wrote_it_teaches_nothing(office, mailer):
    b, _ = teachable(mailer)
    b.instant("send it")
    b.taste.tick(0, False)
    assert not b.taste.waiting


def test_what_the_user_says_to_change_is_learned_from(office, mailer):
    b, _ = teachable(mailer, "A 7 in Chemistry")
    say(b, "make it shorter")
    (w,) = b.taste.waiting
    assert w["after"] == "A 7 in Chemistry" and "shorter" in w["said"]


def test_one_the_user_changes_and_sends_from_outlook_themselves(office, mailer):
    b, _ = teachable(mailer)
    now = b.taste.clock() + 200
    b.taste.clock = lambda: now
    b.taste.ask = lambda *a, **k: '{"tastes": [], "gone": []}'
    noted, by_hand = [], b.taste.by_hand
    b.taste.by_hand = lambda *a: (noted.append(a), by_hand(*a))
    b.taste.tick(0, False)  # still open
    m = office.windows[0]
    m.Body = "A 7 in Chemistry!"
    office.explorers.append(1)
    m.Send()
    b.taste.tick(0, False)
    b.taste.tick(0, False)
    assert [(a[2], a[3]) for a in noted] == [("A 7 in Chemistry at CHAD", "A 7 in Chemistry!")]
    assert office.starts == 1


def test_looking_for_one_the_user_sent_never_starts_outlook(office, mailer):
    b, _ = teachable(mailer)
    office.open = False
    assert mailer.sent_by_hand() is None and office.starts == 1


def test_one_put_by_for_later_is_learned_from_too(office, mailer):
    b, _ = teachable(mailer)
    office.windows[0].Body = "A 7 in Chemistry!"
    mailer.keep_for_later()
    b.actions.left_by_hand()
    assert len(b.taste.waiting) == 1


@pytest.mark.parametrize("change", ["same", "address", "cc", "bcc"])
def test_outlook_rechecks_the_people_at_send_time(office, mailer, change):
    mailer.draft("Luma Ray", "Meeting", "At six")
    mail = office.windows[0]
    if change == "same":
        mail.Body = "At seven"
        assert mailer.send_draft() == "Sent to Luma Ray."
        return
    if change == "address":
        mail.Recipients.Item = lambda i: types.SimpleNamespace(Resolved=True, Name=mail.To, Address="niva@example.test")
    else:
        setattr(mail, change.upper(), "niva@example.test")
    with pytest.raises(ol.ActionError, match="changed"):
        mailer.send_draft()
    assert not mail.Sent and not office.folders[ol.SENT].mails
