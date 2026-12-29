"""Which Omar: asked once, remembered for that name and way of sending, and never a way round "Shall I send it?"."""
import json
import re

import pytest
from test_messages import FakeWhatsApp, chat, make, say

from jarvis.actions import ActionRunner, Plan
from jarvis.actions.pc import WhichOne
from jarvis.actions.runner import Action
from jarvis.chats import Chats
from jarvis.messages import understand
from jarvis.right_name import RightNames, other_said, taught, the_other

TWO = "- Omar Haddad: 0791234567\n- Omar Khalil: 0790000005\n"
H, K = "962791234567", "962790000005"


def test_he_asks_once_and_then_knows(tmp_path):
    r = make(tmp_path, known=TWO)
    assert say(r, "whatsapp", "Omar") == "Which Omar: Omar Haddad or Omar Khalil?"
    assert r.answer_pending("Khalil").startswith("To Omar Khalil on WhatsApp")
    r.answer_pending("yes")
    assert say(r, "whatsapp", "omar", "Bring the ball") == 'To Omar Khalil on WhatsApp: "Bring the ball" Shall I send it?'
    assert r.pending.allow == "" and len(r.messages.whatsapp.sent) == 1  # it still waits for a yes, whatever he may do without asking
    assert r.answer_pending("no") and len(r.messages.whatsapp.sent) == 1


def test_the_full_name_still_goes_to_that_one(tmp_path):
    r = make(tmp_path, known=TWO)
    say(r, "whatsapp", "Omar"); r.answer_pending("Khalil"); r.answer_pending("yes")
    assert say(r, "whatsapp", "Omar Haddad").startswith("To Omar Haddad on WhatsApp")
    r.answer_pending("no")
    assert say(r, "whatsapp", "Omar").startswith("To Omar Khalil")


@pytest.mark.parametrize("said", ["the other Omar", "No, the other Omar.", "no, not that one, the other one", "I meant the other Omar", "send it to the other Omar", "No, Omar Khalil", "I meant Khalil"])
def test_the_other_one_is_asked_about_afresh_and_remembered(tmp_path, said):
    r = make(tmp_path, known=TWO)
    say(r, "whatsapp", "Omar"); r.answer_pending("Haddad")
    asked = r.answer_pending(said)
    assert asked == 'To Omar Khalil on WhatsApp: "Padel is at six" Shall I send it?' and not r.messages.whatsapp.sent
    r.answer_pending("yes")
    assert r.messages.whatsapp.sent == [(K, "Padel is at six")]
    assert say(r, "whatsapp", "Omar", "Hi").startswith("To Omar Khalil")
    assert r.answer_pending("the other one").startswith("To Omar Haddad")


def test_asking_for_the_other_one_from_the_start(tmp_path):
    assert understand("Message the other Omar on WhatsApp that I'm late").to == "the other Omar"
    assert understand("Message the group on WhatsApp that I'm late") is None
    r = make(tmp_path, known=TWO)
    assert say(r, "whatsapp", "the other Omar").startswith("Which Omar")  # other than whom?
    r.answer_pending("Haddad"); r.answer_pending("yes")
    assert say(r, "whatsapp", "the other Omar", "Hi").startswith("To Omar Khalil")


@pytest.mark.parametrize("known,people,why", [("- Omar Haddad: 0791234567\n", [], "I only know of one Omar"), ("", [], "I don't know of any Omar")])
def test_the_other_one_is_never_the_only_one_he_knows(tmp_path, known, people, why):
    r = make(tmp_path, known=known, whatsapp=FakeWhatsApp(people=people))
    assert why in say(r, "whatsapp", "the other Omar", "Hi")
    assert not r.awaiting() and not r.messages.whatsapp.sent


def test_an_email_address_he_has_never_seen_is_not_taken_for_the_remembered_one():
    r = RightNames()
    r.learn("email", "Omar", [["omar@one.com", "Omar Haddad"], ["omar@two.com", "Omar Khalil"]], 0, "Omar Haddad")
    assert r.best("email", "Omar", [["omar@one.com", "Omar Haddad"], ["omar@two.com", "Omar Khalil"]]) == 0
    assert r.best("email", "Omar", [["omar@else.com", "Omar Haddad"], ["omar@two.com", "Omar Khalil"]]) is None


def test_the_other_one_right_after_it_went(tmp_path):
    r = make(tmp_path, known=TWO)
    r.messages.chats = Chats(r.messages)
    assert r.messages.replying("no, the other Omar") is None
    say(r, "whatsapp", "Omar"); r.answer_pending("Haddad"); r.answer_pending("yes")
    a = r.messages.replying("No, the other Omar!")
    assert r.run(Plan(actions=[a])) == 'To Omar Khalil on WhatsApp: "Padel is at six" Shall I send it?'
    assert len(r.messages.whatsapp.sent) == 1
    assert r.messages.replying("the other Sara") is None


def test_the_other_one_may_never_have_been_written_to(tmp_path):
    r = make(tmp_path, known="- Omar Haddad: 0791234567\n", whatsapp=FakeWhatsApp(people=["Omar Haddad", "Omar Khalil 🎾"]))
    assert say(r, "whatsapp", "Omar").startswith("To Omar Haddad")
    assert r.answer_pending("the other Omar").startswith("To Omar Khalil 🎾 on WhatsApp")
    r.answer_pending("yes")
    assert r.messages.whatsapp.sent == [("Omar Khalil 🎾", "Padel is at six")]
    assert say(r, "whatsapp", "Omar").startswith("To Omar Khalil 🎾")


def test_with_no_other_one_nothing_goes(tmp_path):
    r = make(tmp_path, known="- Omar Haddad: 0791234567\n")
    say(r, "whatsapp", "Omar")
    assert "The only Omar I can find is Omar Haddad, so nothing is sent." in r.answer_pending("the other Omar")
    assert not r.messages.whatsapp.sent and not r.awaiting()


def test_two_in_whatsapp_who_are_in_no_contacts(tmp_path):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=["Omar Haddad", "Omar Khalil"]))
    assert say(r, "whatsapp", "Omar") == "Which Omar: Omar Haddad or Omar Khalil?"
    assert r.answer_pending("the first one").startswith("To Omar Haddad")
    assert r.answer_pending("no, the other one").startswith("To Omar Khalil")
    assert r.answer_pending("no")
    assert say(r, "whatsapp", "Omar").startswith("To Omar Khalil")


def test_a_new_omar_is_asked_about(tmp_path):
    r = make(tmp_path, known=TWO)
    say(r, "whatsapp", "Omar"); r.answer_pending("Khalil"); r.answer_pending("no")
    with open(tmp_path / "contacts.md", "a") as f:
        f.write("- Omar Nasser: 0790000009\n")
    assert say(r, "whatsapp", "Omar").startswith("Which Omar: Omar Haddad, Omar Khalil or Omar Nasser")
    r.answer_pending("Khalil"); r.answer_pending("no")
    assert say(r, "whatsapp", "Omar").startswith("To Omar Khalil")
    asked = None
    asked = r.answer_pending("the other Omar")
    assert asked == "Which Omar: Omar Haddad or Omar Nasser?"
    assert r.answer_pending("Nasser").startswith("To Omar Nasser")


def test_people_of_the_very_same_name_are_told_apart(tmp_path):
    r = make(tmp_path, known="- Omar: 0791234567\n- Omar 🎾: 0790000005\n")
    assert say(r, "whatsapp", "Omar") == "Which Omar: Omar, whose number ends in 567 or Omar 🎾, whose number ends in 005?"
    assert r.answer_pending("the one ending 005").startswith("To Omar 🎾 on WhatsApp")


def test_whatsapp_and_discord_are_remembered_apart(tmp_path):
    r = make(tmp_path, ("Omar H", "omarh"), ("Omar K", "omark"), known=TWO)
    say(r, "whatsapp", "Omar"); r.answer_pending("Khalil"); r.answer_pending("no")
    assert say(r, "discord", "Omar").startswith("Which Omar")
    r.moved_on()


def test_the_other_one_on_discord_presses_nothing(tmp_path):
    r = make(tmp_path, ("Omar H", "omarh"), ("Omar K", "omark"))
    assert "username omarh" in say(r, "discord", "Omar")
    assert "Omar H" in r.answer_pending("the first")
    said = r.answer_pending("no, the other one")
    assert "still in the box of your Discord chat with Omar H" in said and "Omar K" in said
    assert r.pc.view.box == {"Omar H": "Padel is at six", "Omar K": "Padel is at six"}
    r.answer_pending("no")
    assert "Omar K" in say(r, "discord", "Omar")
    assert "Omar H" in r.answer_pending("no, the other Omar") and "Omar H" in (r.moved_on() or say(r, "discord", "Omar"))


def test_saying_whom_he_means(tmp_path):
    assert taught("When I say Omar, I mean Omar Haddad.") == ("Omar", "Omar Haddad") and taught("forget which Omar I mean") == ("Omar", "")
    assert not any(map(taught, ("when I say lights out, turn off the PC", "when I say go I mean start the timer", "by Friday I mean the 9th", "I mean Omar Haddad")))
    r = make(tmp_path, known=TWO)
    r.messages.chats = Chats(r.messages)
    assert r.messages.replying("When I say Omar, I mean Omar Nobody") is None  # nobody he knows
    assert "Omar is Omar Haddad from now on" in r.run(Plan(actions=[r.messages.replying("When I say Omar, I mean Omar Haddad")]))
    assert say(r, "whatsapp", "Omar").startswith("To Omar Haddad")
    r.answer_pending("no")
    assert "ask you which Omar" in r.run(Plan(actions=[r.messages.replying("Forget which Omar I mean")]))
    assert say(r, "whatsapp", "Omar").startswith("Which Omar")


@pytest.mark.parametrize("said,other", [("the other one", ""), ("no the other Omar please", "Omar"), ("not him, the other guy", ""), ("the other day", "day"), ("play the other song", None),
                                        ("what's the other one", None), ("send it", None), ("open the other window", None)])
def test_what_counts_as_the_other_one(said, other):
    assert other_said(said) == other


def test_the_other_with_nobody_named():
    assert the_other("the other Omar") == "Omar" and the_other("the other one") == the_other("Omar") == ""


def test_it_is_kept_and_a_broken_file_is_no_trouble(tmp_path):
    f = tmp_path / "w" / "names.json"
    RightNames(f).learn("whatsapp", "Omar", [["Omar Haddad"], ["Omar Khalil"]], 1, "Omar Khalil")
    assert RightNames(f).best("whatsapp", "omar", [["Omar Khalil"], ["Omar Haddad"]]) == 0
    assert RightNames(f).best("email", "Omar", [["Omar Khalil"], ["Omar Haddad"]]) is None
    f.write_text(json.dumps({"whatsapp omar": {"way": 1}, "x": 3}))
    assert RightNames(f).kept == {}
    f.write_text("[")
    assert RightNames(f).kept == {}


# ---------- reading ----------
def test_reading_goes_by_it_unless_the_other_one_has_just_written(tmp_path):
    r = make(tmp_path)
    wa, r.messages.chats = r.messages.whatsapp, Chats(r.messages)
    wa.chats = [chat("Omar Haddad", "See you"), chat("Omar Khalil", "Ok")]
    wa.messages = [{"id": "1", "mine": False, "who": "", "text": "Ok", "at": "", "status": ""}]
    assert r.messages.chats._one("Omar", "")[1].startswith("Which Omar")
    r.answer_pending("Khalil")
    assert wa.opened == ["Omar Khalil"]
    assert not r.messages.chats._one("Omar", "")[1].startswith("Which") and wa.opened[-1] == "Omar Khalil"
    wa.chats[0]["unread"] = 1
    assert r.messages.chats._one("Omar", "")[1].startswith("Which Omar")


# ---------- email ----------
class Mail:
    """An Outlook that knows two Omars."""
    people = {"omar@one.com": "Omar Haddad", "omar@two.com": "Omar Khalil"}

    def __init__(self):
        self.which, self.has_draft, self.drafts, self.sent, self.out_of_sight = None, False, [], [], True

    def draft(self, to, subject, body, again=False, show=False):
        self.drafts.append((to, again))
        self.which, self.has_draft = None, False
        for p in re.split(", | and ", to):
            if p == "Omar":
                self.which = WhichOne("Omar", list(self.people.items()))
                return f"The email is written. {self.which}"
        self.has_draft = True
        return f"It's to {' and '.join(self.people.get(p, p) for p in re.split(', | and ', to))}. Shall I send it?"

    def send_draft(self):
        self.has_draft = False
        self.sent.append(self.drafts[-1][0])
        return "Sent."

    def discard_draft(self): self.has_draft = False
    def last_sent(self): return None
    def show_draft(self): return False


def mail(tmp_path):
    r = ActionRunner(make(tmp_path).pc, Mail(), settle_seconds=0)
    return r, lambda to="Omar": r.run(Plan(actions=[Action("email_draft", "", to=to, subject="Lab", text="The graphs are done.")]))


def test_an_email_to_one_of_two(tmp_path):
    r, write = mail(tmp_path)
    assert "Which Omar do you mean: Omar Haddad, at omar@one.com; or Omar Khalil, at omar@two.com?" in write()
    assert "It's to Omar Khalil. Shall I send it?" in r.answer_pending("Khalil") and not r.outlook.sent
    assert "Omar Haddad" in r.answer_pending("no, the other Omar") and not r.outlook.sent
    r.answer_pending("yes")
    assert r.outlook.sent == ["omar@one.com"]
    assert "It's to Omar Haddad and Sara" in write("Omar and Sara") and r.pending.allow == ""
    assert "Omar Khalil and Sara" in r.answer_pending("No, Omar Khalil")
    r.answer_pending("no")
    assert "Omar Haddad" in write("the other Omar")
    assert r.outlook.sent == ["omar@one.com"]


def test_an_email_to_the_other_omar_when_only_one_turns_up_is_not_written(tmp_path):
    r, write = mail(tmp_path)
    r.outlook.people = {}
    r.outlook.draft = lambda *a, **k: setattr(r.outlook, "has_draft", True) or "It's to Omar. Shall I send it?"
    assert "I only find one Omar to email" in write("the other Omar")
    assert not r.awaiting() and not r.outlook.has_draft


@pytest.mark.parametrize("status,private", [("waiting", False), ("failed", False), ("delivered", True)])
def test_the_other_one_never_reuses_an_older_or_private_message(tmp_path, status, private):
    r = make(tmp_path, whatsapp=FakeWhatsApp("sent", status))
    person = {"name": "Nima Vale", "phone": "962795550012"}
    r.messages.send_kept(person, "First message")
    r.messages.send_kept(person, "Second message", private=private)
    assert r.messages.replying("No, the other Nima") is None
    assert not r.awaiting()


def test_changing_the_recipient_after_an_edit_keeps_the_new_words_and_waits(tmp_path):
    wa = FakeWhatsApp(people=["Nima Vale", "Nima Bell"])
    r = make(tmp_path, whatsapp=wa)
    assert "Which Nima" in say(r, "whatsapp", "Nima")
    r.answer_pending("the second one")
    r.answer_pending("change the text to see you soon")
    readback = r.answer_pending("the other Nima")
    assert "Nima Vale" in readback and "See you soon" in readback
    assert not wa.sent and not r.pending.allow
    r.answer_pending("yes")
    assert wa.sent == [("Nima Vale", "See you soon")]


@pytest.mark.parametrize("when", ["choice", "send", "remembered", "other"])
def test_a_name_choice_and_its_email_stay_with_the_asking_device(tmp_path, when):
    r, write = mail(tmp_path)
    write()
    if when != "choice":
        r.answer_pending("Khalil")
    if when == "remembered":
        r.answer_pending("no")
        write()
    if when == "other":
        r.answer_pending("the other one")
    assert r.awaiting()
    r.message_turn = lambda: ("phone", float("inf"))
    r.answer_pending("Khalil" if when == "choice" else "yes")
    assert not r.outlook.sent and not r.awaiting()
