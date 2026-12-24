"""Learning a misheard person's name from one correction. The mishearings and corrections are from real logs."""
import time
from collections import deque

import pytest

from jarvis import main as jmain
from jarvis.brain import Reply
from jarvis.heard_names import HeardNames
from jarvis.messages import Contacts
from jarvis.notes import Notes, correct_names
from jarvis.router import Decision

PEOPLE = "# Classmates\n\n- Abbas Hourani\n- Omar Daoud\n- Omar Hijazi\n- Salem Nouri\n- Mr Tamer Yaseen - Physics\n- Mr Sami Haddad\n- Lina Odeh\n"
NOT_FOUND = "I couldn't find {} in your contacts, so please check the To line. The draft is open on screen. Say send it when it's ready."


@pytest.fixture
def names(tmp_path):
    (tmp_path / "notes.md").write_text(PEOPLE)
    return lambda: HeardNames(tmp_path / "w" / "heard.json", Notes(tmp_path / "notes.md"), me="Mohammed")


def teach(n, heard, reply, correction, spoken=True):
    n.note(heard, reply, spoken=spoken)
    return n.correct(correction)


@pytest.mark.parametrize("heard, reply, correction, later, meant", [
    ("Send our Berson email congratulating him on getting a 7 in Chemistry at Jal.", NOT_FOUND.format("Berson"),
     "No, Abbas and chemistry, HL.", "Email our Berson about padel", "Email Abbas about padel"),
    ("Hamad's school profile, not Salem's.", "Nothing is open on your school profile yet.", "No, Mohammed's.",
     "Open Hamad's school profile", "Open Mohammed's school profile"),
    ("Write an email to Amr.", "I don't have an Amr in your notes, sir, so I can't tell who that is.", "Omar, Omar",
     "Tell Amr I'm late", "Tell Omar I'm late"),
    ("Hijazod!", "Did you mean Omar Hijazi, sir, or Omar Daoud?", "The first one, Hijazi, Hijazi",
     "Email Hijazod.", "Email Hijazi."),
    ("Email Berson that padel is off", NOT_FOUND.format("Berson"), "I meant Abbas, bro", "Is Berson coming?", "Is Abbas coming?"),
    ("Are Hamad and Omar coming?", "I don't know, sir.", "No, Mohammed", "Are Hamad and Omar here?", "Are Mohammed and Omar here?"),
    ("What did Berson say?", "I don't know, sir.", "No, no, I said Abbas.", "Ask Berson.", "Ask Abbas."),
    ("Email Berson.", NOT_FOUND.format("Berson"), "Not Berson, Abbas.", "Email Berson.", "Email Abbas."),
    ("Email Berson.", NOT_FOUND.format("Berson"), "Abbas, not Berson", "Email Berson.", "Email Abbas."),
    ("Email Berson.", NOT_FOUND.format("Berson"), "No, send it to Abbas Hourani", "Email Berson.", "Email Abbas Hourani."),
    ("Email Haddock about the essay", "The draft is open on screen. Shall I send it?", "No, Mr Haddad", "Tell Mr Haddock hi", "Tell Mr Haddad hi"),
    ("Email Mr Haddock", "The draft is open on screen. Shall I send it?", "No, Haddad", "Tell Mr Haddock hi", "Tell Mr Haddad hi"),
    ("Send a bus an email saying hi", NOT_FOUND.format("a bus"), "Abbas!", "Send a bus an email about padel", "Send Abbas an email about padel"),
])
def test_one_correction_is_enough(names, heard, reply, correction, later, meant):
    n = names()
    assert n.fix(later) == later
    assert teach(n, heard, reply, correction)
    assert n.fix(later) == meant
    assert names().fix(later) == meant  # after a restart too


@pytest.mark.parametrize("reply", ["Who should I address the congratulations email to, sir?",
                                   "What's the email address for the person who got a 7?", "Who do you mean, sir?"])
def test_he_asked_who_it_was(names, reply):
    n = names()
    assert teach(n, "Send our Berson email congratulating him on getting a 7 in Chemistry HL.", reply, "No, Abbas")
    assert n.fix("Email our Berson") == "Email Abbas"


@pytest.mark.parametrize("heard, reply, said", [
    ("Email our Berson about padel", NOT_FOUND.format("Berson"), "No, Mohammed's."),  # his own: not who it was for
    ("Email our Berson about padel", NOT_FOUND.format("Berson"), "Salmeen!"),         # not near enough to anyone
    ("Email Omar about padel", "The draft is open on screen. Shall I send it?", "No, Abbas"),            # changed their mind
    ("Email Karim about padel", "The draft is open on screen. Shall I send it?", "No, send it to Abbas"),  # someone not in the notes
    ("Email Berson about padel", NOT_FOUND.format("Berson"), "Email Abbas about chess"),                    # a new request
    ("Email Berson about padel", NOT_FOUND.format("Berson"), "No, Khalid"),                                 # nobody known
    ("Email Berson about padel", NOT_FOUND.format("Berson"), "No, make it shorter. Abbas likes that."),
    ("Email Berson about padel", NOT_FOUND.format("Berson"), "Tell Omar I'm late"),
    ("Email Berson about padel", NOT_FOUND.format("Berson"), "Yes, send it"),
    ("Email the teacher", NOT_FOUND.format("teacher"), "No, Mr Tamer Yaseen"),
    ("Email my cousin", NOT_FOUND.format("my cousin"), "No, Abbas"),
    ("Email Sam about padel", NOT_FOUND.format("Sam"), "Actually, Abbas instead"),
    ("Who painted the Mona Lisa?", "Leonardo da Vinci.", "No, Lina"),
    ("Is it raining in Amman?", "No, sir.", "No, Omar"),
    ("What's the capital of Peru?", "Lima.", "No, I said Omar"),
])
def test_nothing_is_learned_from(names, heard, reply, said):
    n = names()
    assert teach(n, heard, reply, said) is None and n.learned == {}


def test_a_typed_name_was_not_misheard(names):
    assert teach(names(), "Email Berson", NOT_FOUND.format("Berson"), "No, Abbas", spoken=False) is None


def test_a_correction_can_take_two_goes(names):
    n = names()
    n.note("Email our Berson about padel", NOT_FOUND.format("Berson"))
    n.note("No, a bath", "I'm not sure who you mean, sir.")
    assert n.correct("Abbas!") and n.fix("Email our Berson") == "Email Abbas"


def test_an_old_request_is_not_what_is_corrected(names):
    now = [0.0]
    n = names()
    n.clock = lambda: now[0]
    n.note("Email Berson about padel", NOT_FOUND.format("Berson"))
    now[0] = 600
    assert n.correct("No, Abbas") is None


def test_only_where_it_is_that_person(names):
    n = names()
    n.learned = {"Hamad": "Mohammed", "a bus": "Abbas", "our Berson": "Abbas"}
    for same in ("Who is Hamad Kareem?", "Who is King Hamad?", "Ask Sheikh Hamad", "There's a bus to Aqaba", "Is there a bus?",
                 "text a bus company", "Tell me about Hamadan", "a hamad"):
        assert n.fix(same) == same
    assert n.fix("Email Berson") == "Email Abbas" and n.fix("Berson's email") == "Abbas's email"


def test_a_real_person_added_later_is_left_alone(names, tmp_path):
    n = names()
    n.learned = {"Hamad": "Mohammed"}
    (tmp_path / "notes.md").write_text(PEOPLE + "- Hamad Saleh\n")
    n.notes._mtime = None
    assert n.fix("Email Hamad") == "Email Hamad"


def test_it_can_be_taken_back(names):
    n = names()
    n.learned = {"Hamad": "Mohammed"}
    assert n.fix("Email Hamad about padel") == "Email Mohammed about padel"
    n.note("Email Hamad about padel", "The draft is open on screen. Shall I send it?")
    assert n.fix("No, I said Hamad") == "No, I said Hamad"
    assert "Hamad" in n.correct("No, I said Hamad")
    assert n.fix("Email Hamad") == "Email Hamad" and names().learned == {}


def test_a_broken_file_is_ignored(names, tmp_path):
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "heard.json").write_text("[oops")
    assert names().fix("Email Berson") == "Email Berson"


def test_possessives_are_corrected_from_the_notes():
    assert correct_names("not Salm's", ["Salem Nouri"]) == "not Salem's"
    assert correct_names("Open Salem's profile", ["Salem Nouri"]) == "Open Salem's profile"
    assert correct_names("Marvel's film", ["Maribel Khoury"]) == "Marvel's film"


@pytest.mark.parametrize("heard, meant", [
    ("Tell Abbas I'm late", "Tell Abbas I'm late"), ("Tell Abbas I am late", "Tell Abbas I am late"),
    ("Ask Salem I'm coming, right?", "Ask Salem I'm coming, right?"), ("Tell Abbas A levels are off", "Tell Abbas A levels are off"),
    ("I meant Abba's.", "I meant Abbas."), ("Send Abba's an email", "Send Abbas an email"), ("Abbas's email", "Abbas's email"),
    ("Tell Abas Hourani I'm late", "Tell Abbas Hourani I'm late"),
])
def test_only_the_name_is_changed(heard, meant):
    assert correct_names(heard, ["Abbas Hourani", "Salem Nouri"]) == meant


def test_the_right_name_can_be_a_little_misheard_too(names):
    n = names()
    assert teach(n, "Email our Berson about padel", NOT_FOUND.format("Berson"), "Abbaaz!") and n.fix("Email our Berson") == "Email Abbas"
    n = names()
    assert teach(n, "Email our Berson about padel", NOT_FOUND.format("Berson"), "No, Khalid") is None


def test_he_guessed_who_it_was_and_is_told_so(names):
    """The planner knew who "our Berson" was and wrote to Abbas; the correction still teaches it."""
    n = names()
    n.note("Send our Berson an email", "The draft is open on screen. Shall I send it?", to="Abbas Hourani")
    assert n.correct("No, Abbas") and n.fix("Email our Berson") == n.fix("Email Berson") == "Email Abbas"


# --- in the whole program ---
from test_messages import make  # noqa: E402
from test_messages import say as send  # noqa: E402
from test_repeating import email, jarvis, plan, respond  # noqa: E402
from test_voice_loop import talk  # noqa: E402


@pytest.mark.parametrize("correction", ["No, Abbas", "Abbas!", "I said Abbas, bro"])
def test_the_whole_conversation(tmp_path, correction):
    brain, model = jarvis(tmp_path, plan(email("Well done!", to="Berson")), plan(email("Well done!", to="Abbas")))
    (tmp_path / "notes.md").write_text(PEOPLE)
    outlook = brain.actions.outlook
    draft = outlook.draft
    outlook.draft = lambda to, *a, **k: NOT_FOUND.format(to) if draft(to, *a, **k) and to == "Berson" else "The draft is open on screen. Shall I send it?"
    respond(brain, "Send an email to our Berson saying well done")
    said, entry = respond(brain, correction)
    assert said[0] == "Abbas. I'll know next time." and said[-1].endswith("Shall I send it?")
    assert entry["learned_name"] == {"our Berson": "Abbas"} and [c[1] for c in outlook.calls if c[0] == "draft"] == ["Berson", "Abbas"]
    assert brain.heard_names.fix("Email our Berson") == "Email Abbas"


def test_the_first_words_come_before_an_instant_answer(tmp_path):
    brain, _ = jarvis(tmp_path)
    (tmp_path / "notes.md").write_text(PEOPLE)
    brain.heard_names.note("Is Amr there?", "I don't know an Amr, sir.")
    brain.instant = lambda text: Reply(text="Yes.", spoken="Yes.", decision=Decision("instant", "x"), model="instant")
    said, _ = respond(brain, "No, Omar")
    assert said == ["Omar. I'll know next time.", "Yes."]


def test_by_voice(monkeypatch, tmp_path):
    (tmp_path / "notes.md").write_text(PEOPLE)
    heard = []
    monkeypatch.setattr(jmain, "respond", lambda brain, sp, text, bus, misheard=None: heard.append((text, misheard)))
    monkeypatch.setattr(HeardNames, "learned", {"our Berson": "Abbas"}, raising=False)
    monkeypatch.setattr(HeardNames, "__init__", lambda self, *a, **k: vars(self).update(
        notes=Notes(tmp_path / "notes.md"), me="", contacts=None, _recent=deque(), clock=time.time))
    talk(monkeypatch, ["Email our Berson about chemistry at Jal"], one_breath=[True], notes=Notes(tmp_path / "notes.md"))
    assert heard == [("Email Abbas about chemistry HL", "Email our Berson about chemistry at Jal")]


# --- WhatsApp and Discord ---
@pytest.mark.parametrize("app, question", [("whatsapp", "I can't find Berson in your WhatsApp."), ("discord", "I can't find Berson on Discord.")])
@pytest.mark.parametrize("correction", ["No, Abbas", "Abbas!"])
def test_a_message_is_redone_for_the_right_person(names, tmp_path, app, question, correction):
    n, runner = names(), make(tmp_path)
    asked = send(runner, app, "Berson")
    assert asked.startswith(question)
    assert teach(n, "Message our Berson that padel is at six", asked, correction)
    runner.misheard = ["Berson"]
    assert runner.answer_pending(correction) is None and not runner.awaiting()  # "Abbas" isn't his username
    assert "Padel is at six" in runner.changing


def test_people_in_contacts_are_known_too(names, tmp_path):
    n = names()
    n.contacts = Contacts(tmp_path / "contacts.md")
    (tmp_path / "contacts.md").write_text("- Dana Karmi: +962 79 123 4567\n")
    assert teach(n, "Message Donna that I'm late", "I can't look for Donna yet, because WhatsApp isn't linked to me.", "No, Dana")
    assert n.fix("Message Donna") == "Message Dana"
