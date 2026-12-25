"""The second look before "Shall I send it?": what it catches, what it leaves alone, and that a yes still sends."""
import os
import time
from datetime import datetime
from types import SimpleNamespace

import pytest

from jarvis.actions import ActionRunner, Plan
from jarvis.actions.runner import Action
from jarvis.messages import Contacts, Messages
from jarvis.second_look import MOST, Concern, Going, SecondLook, clocks, own_words, say_first
from tests.test_messages import PHONE, FakeWhatsApp

NOW = datetime(2026, 12, 26, 15, 0)  # a Saturday
PADEL = dict(subject="Padel", start=datetime(2026, 12, 27, 18, 0), end=datetime(2026, 12, 27, 19, 30), all_day=False)


class Known:
    def __init__(self, *names):
        self.names = names

    def find(self, name):
        return [SimpleNamespace(name=n) for n in self.names if set(name.lower().split()) <= set(n.lower().split())]


def looker(**k):
    k.setdefault("contacts", lambda: Known("Omar Khalil", "Sara Haddad", "Omar Said", "Laith Nasser"))
    k.setdefault("events", lambda: (NOW, [PADEL]))
    return SecondLook(now=lambda: NOW, **k)


def said(words, who="Laith Nasser", app="WhatsApp", look=None, **k):
    found = (look or looker()).look(Going(app, (who,) if isinstance(who, str) else who, words, **k))
    return " ".join(c.say for c in found)


# ---------- dates ----------
@pytest.mark.parametrize("words,says", [
    ("See you on Friday the 7th", "The 7th isn't a Friday"), ("Meet on Friday 2 January", "2 January is a Saturday, not a Friday"), ("Let's meet on January 3rd, Friday", "a Sunday, not a Friday"),
    ("Can we meet on Friday, January 2nd?", "a Saturday"), ("The trip is on 5 January (Monday)", "a Tuesday, not a Monday"), ("See you on 31 November", "no 31st of November"), ("It's due 29 February 2027", "no 29th of February"),
    ("See you on 20 December", "has gone by"), ("Happy new year! Let's meet on 5 January 2026", "5 January 2026 has gone by"), ("Padel tomorrow (Monday)", "Tomorrow is Sunday, not Monday"),
    ("Tomorrow, Friday, works for me", "Tomorrow is Sunday"), ("Padel is at seven tomorrow", "Your calendar has Padel at 6 PM"), ("Padel is at 6:30 on Sunday", "Your calendar has Padel at 6 PM")])
def test_a_wrong_date_is_caught(words, says):
    assert says in said(words)


@pytest.mark.parametrize("words", [
    "See you on Friday the 1st", "See you on Friday 1 January", "New Year's is on Friday, 1 January 2027", "Your exam is on 14 May, a Friday", "See you tomorrow, Sunday", "Sat 26 Dec was fun",
    "I was away on 20 December", "25 December was great, see you soon", "I got it from the lesson on 20 December, see you soon", "tomorrow Friday or Saturday all work", "Come tomorrow, Monday or Tuesday",
    "5 may be late", "Friday 2 of us come", "I'll bring 3 friends on Friday 7 pm", "come at 5 sat outside", "My number is 079 123 4567", "Sun 3 marks", "It ends 29 February 2028",
    "Padel is at six tomorrow", "Padel is on till 7:30 tomorrow", "Can we move padel to seven tomorrow?", "Shall we play padel at seven tomorrow instead", "Padel at 7 on Friday", "Leave for padel at 5 tomorrow",
    "I can't tomorrow, Friday works though", "Not today, Saturday I'm free", "I'm busy today and tomorrow, Sunday is better", "Thursday 3rd period", "Monday 1st lesson", "Friday 2nd half", "I sat 3rd row",
    "Thanks for coming on 20 December", "Sorry I couldn't make it to the meeting on 18 December", "Here is my commentary due 18 December. Sorry it is late.", "Commentary due 18 December, sorry it's late", "The score on Sat was 5 to 3", "It costs 20 on Monday, 30 on Tuesday"])
def test_a_date_that_could_be_right_is_left_alone(words):
    assert said(words) == ""


def test_just_after_midnight_tomorrow_may_be_today():
    look = looker()
    look.now = lambda: datetime(2026, 12, 27, 1, 0)
    assert said("See you tomorrow, Sunday", look=look) == "" and said("See you tomorrow, Monday", look=look) == "" and said("See you tomorrow, Friday", look=look)


def test_what_goes_later_may_mean_its_own_tomorrow():
    assert said("See you tomorrow, Tuesday", at=datetime(2026, 12, 28, 9)) == "" and said("See you tomorrow, Sunday", at=datetime(2026, 12, 28, 9)) == ""


def test_it_says_what_the_user_said():
    assert said("Friday works for me", asked="tell him Thursday works") == "You said Thursday, but it says Friday."
    assert said("See you at 7", asked="tell him see you at half past six") == "You said 6:30, but it says 7."
    for words, asked in (("See you at 6:30", "tell him half past six"), ("Friday works", "tell him Friday or Thursday works"), ("I'll be there by then", "tell him Thursday"), ("See you at 18:00", "tell him 6"),
                         ("Come at 7", ""), ("Come at 4:50", "come at ten to five"), ("Come at 6:05", "come at five past six"), ("Open 10 to 5", "from ten to five")):
        assert said(words, asked=asked) == "", words
    assert said("See you Friday", asked="message him on Thursday that see you Friday") == ""


def test_an_old_calendar_isnt_gone_by():
    assert said("Padel is at seven tomorrow", look=looker(events=lambda: (datetime(2026, 12, 25, 1), [PADEL]))) == ""
    assert said("Padel is at seven tomorrow", look=looker(events=lambda: (None, []))) == ""


def test_the_times_of_day():
    assert clocks("at six, or 6:45, 7 pm, half past eight, quarter to nine, ten to five") == {(6, 0), (6, 45), (7, 0), (8, 30), (8, 45), (4, 50)}
    assert clocks("at 5 minutes notice, 3 people, 20%, at 2 different places") == set()


# ---------- people ----------
@pytest.mark.parametrize("words,who,app,says", [
    ("hey sara are you coming", "Laith Nasser", "WhatsApp", "greets Sara, but it's going to Laith Nasser"), ("Dear Ms Haddad,\n\nHello.", "Nora Nasif", "email", "greets Ms Haddad"),
    ("Hi Sara,\nHere it is", "omar.khalil@x.com", "email", "greets Sara"), ("Hey Sara, I'm here", "Laith Nasser", "WhatsApp", "greets Sara"), ("Omar, can you come?", "Laith Nasser", "WhatsApp", "greets Omar"), ("Laith is so annoying honestly", "Laith Nasser", "WhatsApp", "talks about Laith"),
    ("Don't tell Laith but it's a surprise", "Laith Nasser", "Discord", "talks about Laith")])
def test_the_wrong_person_is_caught(words, who, app, says):
    assert says in said(words, who, app)


@pytest.mark.parametrize("words,who,app", [
    ("Hey bro what's up", "Laith Nasser", "WhatsApp"), ("Laith is that you?", "Laith Nasser", "WhatsApp"), ("Laith, are you coming?", "Laith Nasser", "WhatsApp"), ("It's Laith's turn", "Laith Nasser", "WhatsApp"),
    ("Hi Zuzu are you up", "Laith Nasser", "WhatsApp"), ("Hi Omar", "عمر", "WhatsApp"), ("مرحبا عمر", "عمر", "WhatsApp"), ("Hi Bob,\nhere", "Robert Smith", "email"), ("Dear Dr Smith,", "jsmith@uni.edu", "email"),
    ("Hi Mohammad,", "Muhammed Ali", "email"), ("Dear Sir or Madam,", "a@uni.edu", "email"), ("Dear Hiring Manager,", "jobs@x.com", "email"), ("Dear Admissions,", "office@uni.edu", "email"),
    ("Hello everyone,", "Nora Nasif", "email"), ("Good morning Ms. Brooks,", "Susan Brooks", "email"), ("Hi Sara and Omar,", ("Omar Khalil",), "email"), ("Hi Sara,", ("Omar Khalil", "Sara Haddad"), "email"),
    ("Hey Omar said he can't come tonight", "Laith Nasser", "WhatsApp"), ("Omar, Zaid and I are going to the mall", "Laith Nasser", "WhatsApp"), ("Hey Sara told me you were sick", "Laith Nasser", "WhatsApp"),
    ("Hey, Sara, Lina and Omar are in my group", "Laith Nasser", "WhatsApp"), ("Hi Miss Sara,", "s.haddad@school.edu", "email"), ("Dear Mr Hani,", "office@school.edu", "email"), ("Dear Dr. John,", "jsmith@uni.edu", "email"),
    ("tell Laith's mum I said thanks", "Laith Nasser", "WhatsApp"), ("Mark has the ball", "Mark Lee", "WhatsApp"), ("Omar is on his way", "Omar Khalil", "WhatsApp")])
def test_a_person_who_could_be_right_is_left_alone(words, who, app):
    assert said(words, who, app) == ""


def test_the_other_omar_has_just_written():
    row = lambda name, **k: {"name": name, "group": False, "unread": 1, "mine": False, **k}  # noqa: E731
    look = looker(chats=lambda: [row("Omar Said")])
    assert said("On my way", "Omar Khalil", asked="message Omar that I'm on my way", look=look) == "Omar Said is the one who has just written to you, and this goes to Omar Khalil."
    assert said("On my way", "Omar Khalil", asked="message Omar Khalil that I'm on my way", look=look) == ""  # they said which
    assert said("On my way", "Omar Khalil", asked="message Omar", look=looker(chats=lambda: [row("Omar Said"), row("Omar Khalil")])) == ""
    assert said("On my way", "Omar Khalil", asked="message Omar", look=looker(chats=lambda: [row("Omar Said", group=True)])) == ""


# ---------- files ----------
@pytest.mark.parametrize("words,names,says", [
    ("Please find my work attached.", (), "nothing is"), ("I've attached the notes", (), "nothing is"), ("Here is my economics IA.", ("Physics IA v3.docx",), "your economics work, but the file is Physics IA v3.docx"),
    ("Attached is my EE", ("TOK essay.docx",), "EE"), ("The PDF is attached.", ("essay.docx",), "PDF")])
def test_the_wrong_file_is_caught(words, names, says):
    assert says in said(words, "Nora Nasif", "email", names=names)


@pytest.mark.parametrize("words,names", [
    ("Did you get what you attached?", ()), ("I haven't attached it yet", ()), ("Thanks for your attachment", ()), ("I'm quite attached to it", ()), ("Here is my economics IA.", ("Econ_IA_final.docx",)),
    ("My physics teacher needs my economics IA, attached", ("Economics IA.docx",)), ("Attached is my essay", ("draft 2.docx",)), ("Here is my physics IA", ("scan 001.pdf",)),
    ("My physics IA and its data", ("Physics IA.docx", "chemistry data.xlsx")), ("Attached is my TOK essay", ("TOK essay.pdf",)), ("Here it is attached", None), ("I am attached to this topic", ()), ("I've attached my thoughts below", ()), ("Attached is my history essay", ("German unification essay.docx",)),
    ("Here is my IA. Sorry it's late, I had a physics presentation.", ("Economics IA.docx",)), ("Attached is the essay. I'll resume the rest tomorrow.", ("TOK essay.docx",))])
def test_a_file_that_could_be_right_is_left_alone(words, names):
    assert said(words, "Nora Nasif", "email", names=names) == ""


@pytest.mark.parametrize("title,name,caught", [
    ("Essay\nIB History", "French Revolution essay.docx", False), ("Essay\nIB History", "English Civil War essay.docx", False), ("Commentary\nEconomics HL", "Business cycle commentary.docx", False),
    ("Engagement\nGlobal Politics", "Spanish elections engagement.docx", False), ("IA Draft 1\nPhysics", "Physics IA v3.docx", False), ("Commentary\nEconomics HL", "Physics IA.docx", True), ("Essay\nEnglish A", "TOK essay.docx", False),
    ("TOK exhibition\nTheory of Knowledge", "Economics IA.docx", True)])
def test_work_for_toddle(tmp_path, title, name, caught):
    assert bool(looker().look(Going("Toddle", (), "", title, (make(tmp_path, name),)))) is caught


def make(folder, name, age=0, text="words"):
    p = folder / name
    p.write_text(text, encoding="utf-8")
    os.utime(p, (time.time() - age, time.time() - age))
    return str(p)


def files(path, words="Here you go", look=None, **k):
    return (look or looker()).look(Going("email", ("Nora",), words, files=(path,), **k))


def test_an_older_version(tmp_path):
    old, new = make(tmp_path, "Physics IA v3.docx", 900), make(tmp_path, "Physics IA v4.docx", 10)
    make(tmp_path, "Physics IA v9 Omar.docx"), make(tmp_path, "Chemistry IA v8.docx"), make(tmp_path, "~$ysics IA v7.docx")
    c, = files(old)
    assert c.newer == new and "There's a newer version, Physics IA v4.docx" in c.say
    assert not files(new) and not files(old, asked="email Nora version three of my physics IA") and not files(old, asked="send her the old physics IA")
    assert "It says version 4, but the file is Physics IA v3.docx" in files(old, "This is version 4")[0].say


def test_a_pdf_older_than_its_document_and_an_empty_file(tmp_path):
    pdf = make(tmp_path, "Essay.pdf", 900)
    make(tmp_path, "Essay.docx", 10)
    assert files(pdf)[0].say == "Essay.docx has changed since that PDF was made."
    make(tmp_path, "Essay.docx", 1000)
    assert not files(pdf)
    assert files(make(tmp_path, "Other.docx", text=""))[0].say == "Other.docx is empty."


def test_changes_not_saved_are_only_asked_about_when_it_is_open(tmp_path):
    asked = []
    look = looker(changed=lambda path: asked.append(path) or True)
    path = make(tmp_path, "Essay.docx")
    assert not files(path, look=look) and not asked  # Word isn't bothered
    make(tmp_path, "~$say.docx")
    assert "changes you haven't saved" in files(path, look=look)[0].say


def test_a_slow_disk_doesnt_hold_it_up(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.second_look.FILES_WAIT", 0.1)
    make(tmp_path, "~$say.docx")
    began = time.monotonic()
    assert not files(make(tmp_path, "Essay.docx"), look=looker(changed=lambda path: time.sleep(1) or True)) and time.monotonic() - began < 0.6


# ---------- as a whole ----------
def test_it_is_quick_quiet_when_broken_and_says_little():
    look = looker()
    look.look(Going("WhatsApp", ("Laith",), "warm up"))
    began = time.perf_counter()
    for _ in range(50):
        look.look(Going("email", ("Laith",), "I'll be there at six on Friday, see you with the others. " * 20))
    assert (time.perf_counter() - began) / 50 < 0.1
    bad = looker(contacts=lambda: 1 / 0, events=lambda: 1 / 0)
    assert said("Hi Sara, padel is at seven tomorrow", look=bad) == ""
    many = looker().look(Going("email", ("Nora",), "Hi Sara,\nattached, see you Friday the 7th", asked="x"))
    assert len(many) == MOST
    off = looker(on=False)
    assert said("See you on Friday the 7th", look=off) == ""


def test_where_it_is_said():
    c = [Concern("The 7th isn't a Friday.", ("x",))]
    assert say_first('To Omar: "Hi" Shall I send it?', c) == 'To Omar: "Hi" One thing first: The 7th isn\'t a Friday. Shall I send it?'
    assert say_first("Shall I send it?", c).endswith(" Shall I send it?") and say_first("Shall I send it?", []) == "Shall I send it?"
    assert own_words("Hello\n\nFrom: Omar\nSent: Friday the 7th\nx") == "Hello" and own_words("Hi\r\n\r\nOn Mon, 7 Dec 2026, Omar wrote:\r\n> x") == "Hi"


@pytest.fixture
def whatsapp(tmp_path):
    r = ActionRunner(None, None)
    r.second_look = looker()
    wa = FakeWhatsApp()
    (tmp_path / "contacts.md").write_text(f"- Laith: +{PHONE}\n", encoding="utf-8")
    r.messages = Messages(r, Contacts(tmp_path / "contacts.md"), wa, None)
    return r, wa


def message(r, text, heard=""):
    r.heard = heard
    return r.run(Plan(actions=[Action("message", "whatsapp", text=text, to="Laith")]))


def test_an_ordinary_message_is_asked_about_as_ever(whatsapp):
    r, wa = whatsapp
    assert message(r, "On my way").endswith('on WhatsApp: "On my way" Shall I send it?')
    assert r.pending.allow == "message" and not r.pending.concerns


@pytest.mark.parametrize("yes", ["yes", "send it", "yes, send it anyway", "send it anyway", "go ahead anyway", "yes anyway", "it's fine", "yes that's fine", "that's okay", "yes, correct"])
def test_a_yes_sends_it_all_the_same_and_it_isnt_brought_up_again(whatsapp, yes):
    r, wa = whatsapp
    asked = message(r, "See you on Friday the 7th")
    assert "One thing first: The 7th isn't a Friday" in asked and asked.endswith("Shall I send it?") and r.pending.question == asked
    assert r.pending.allow == ""  # never answered for them
    r.answer_pending(yes)
    assert [t for _, t in wa.sent] == ["See you on Friday the 7th"]
    assert "One thing" not in message(r, "See you on Friday the 7th")


@pytest.mark.parametrize("unsure", ["that's right", "oh that's right", "No, that's right.", "Correct.", "no, it's fine", "oh right", "good point"])
def test_an_answer_that_could_be_about_either_is_asked_again(whatsapp, unsure):
    r, wa = whatsapp
    message(r, "See you on Friday the 7th")
    assert r.answer_pending(unsure).lower().startswith("yes or no") and not wa.sent
    r.answer_pending("no")
    assert not wa.sent and not r.awaiting()


def test_a_change_goes_to_the_planner_with_what_he_noticed(whatsapp):
    r, wa = whatsapp
    message(r, "See you on Friday the 7th")
    assert r.answer_pending("no, make it Thursday") is None and not wa.sent
    assert "isn't a Friday" in r.changing and "See you on Friday the 7th" in r.changing
    assert "One thing" in message(r, "See you on Friday the 7th")  # a no doesn't settle it


class Outlook:
    """An email with files on it."""
    has_draft, out_of_sight = False, True

    def __init__(self, theirs=()):
        self.on, self.sent, self.theirs = [], [], list(theirs)

    def draft(self, to, subject, body, again=False, *show):
        self.has_draft, self.to, self.subject = True, to, subject
        return f"It's to {to}. Shall I send it?"

    def attach(self, paths):
        self.on += [os.path.basename(p) for p in paths if os.path.basename(p) not in self.on]

    def detach(self, name=""):
        off = [f for f in self.on if all(w in f.lower() for w in __import__("re").findall(r"\w+", name.lower()))]
        self.on = [f for f in self.on if f not in off]
        return off

    attached = lambda self: list(self.on)  # noqa: E731
    files_on = lambda self: self.on + self.theirs  # noqa: E731
    addressed = lambda self: {"to": self.to, "subject": self.subject}  # noqa: E731
    last_sent = lambda self: None  # noqa: E731
    sent_since = lambda self, seconds: False  # noqa: E731

    def send_draft(self):
        self.sent.append(list(self.on))
        self.has_draft = False
        return "Sent."

    def discard_draft(self):
        self.has_draft = False


@pytest.mark.parametrize("said_", ["use the newer one", "Yes, use the newer one.", "No, the latest version please", "attach the new one", "swap it for the newer one"])
def test_use_the_newer_one(tmp_path, said_):
    old, new = make(tmp_path, "Physics IA v1.docx", 900), make(tmp_path, "Physics IA v10.docx", 10)
    ol, told = Outlook(), []
    r = ActionRunner(None, ol)
    r.second_look = looker()
    r._files_for = lambda a: [SimpleNamespace(path=old, name=os.path.basename(old))]
    asked = r.run(Plan(actions=[Action("email_draft", to="Nora", subject="IA", text="Here it is.")]))
    assert "newer version" in asked and asked.endswith("Shall I send it?")
    assert not r.unclear(said_)
    first = r.pending.run
    r.pending.run, r.pending.refused = lambda: (told.append(True), first())[1], lambda: "left"  # as errand_post.py does
    again = r.answer_pending(said_)
    assert r.pending.refused() == "left" and r.pending.allow == ""
    assert ol.on == [os.path.basename(new)] and not ol.sent and "One thing" not in again and again.endswith("Shall I send it?")
    r.answer_pending("yes")
    assert ol.sent == [["Physics IA v10.docx"]] and told == [True]


def test_an_outlook_that_wont_say_whats_on_it_doesnt_stop_the_email():
    ol = Outlook()
    ol.files_on = lambda: 1 / 0
    r = ActionRunner(None, ol)
    r.second_look = looker()
    assert r.run(Plan(actions=[Action("email_draft", to="Nora", subject="Notes", text="I've attached the notes.")])) == "It's to Nora. Shall I send it?" and r.pending.sending


def test_a_file_the_user_put_on_it_counts():
    for theirs, caught in (((), True), (("notes.pdf",), False)):
        r = ActionRunner(None, Outlook(theirs))
        r.second_look = looker()
        assert ("nothing is" in r.run(Plan(actions=[Action("email_draft", to="Nora", subject="Notes", text="I've attached the notes.")]))) is caught


def test_each_of_several_replies_is_named(whatsapp):
    r, _ = whatsapp
    found = r.look_over([Going("email", ("Omar",), "Fine"), Going("email", ("Nora",), "See you on Friday the 7th")])
    assert [c.say[:30] for c in found] == ["In the one to Nora: The 7th is"]
