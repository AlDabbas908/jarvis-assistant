""" "Just Faris, never Abu Faris": somebody called exactly that comes first, and a correction about it is kept the first time. All stand-ins."""
import json
import time

import pytest
import together
from test_corrections import make as corrected
from test_corrections import meant
from test_hands_free import Setup
from test_messages import FakeWhatsApp, chat, make, say

from jarvis.actions import Plan
from jarvis.actions.runner import Action
from jarvis.right_name import RightNames, always_means, exactly

SAID = ["Only Faris. Never Abu Faris. Remember that from now on.",
        "Stop asking me which Faris, always pick Faris.",
        "Whenever I say something about Faris, you ask me which Faris, always choose Faris, not Abu Faris."]


@pytest.mark.parametrize("said", [*SAID, "Faris means Faris, never Abu Faris", "Always go for Faris not Abu Faris, for heaven's sake", "When I say Faris, I always mean Faris, not Abu Faris.",
                                  "Don't ask me which Faris again, it's Faris.", "Jarvis, remember that Faris is just Faris, not Abu Faris", "No, just Faris, never ask me which Faris again",
                                  "whenever I say Faris I mean Faris never Abu Faris", "Never Abu Faris, always Faris"])
def test_it_is_heard_without_a_model(said):
    who, means, never = always_means(said)
    assert who.lower() == means.lower() == "faris" and [n.lower() for n in never] in ([], ["abu faris"])


def test_a_longer_name_can_be_meant_too():
    assert always_means("Stop asking me which Omar, it's always Omar Haddad") == ("Omar", "Omar Haddad", ())


@pytest.mark.parametrize("said", ["Just Faris.", "Always message Faris", "Never tell Faris about it", "Remember that Faris is late", "Whenever Faris texts, tell me", "Always answer Faris, never Omar",
                                  "Stop asking me which playlist, always use the gym playlist", "Always use Chrome, never Edge", "Faris, never mind", "Message Faris, never Abu Faris", "Text Faris not Abu Faris, always", "Send it to Faris not Abu Faris, remember", "Faris is Abu Faris again",
                                  "Do I always go for Faris, never Abu Faris?"])
def test_what_is_something_else(said):
    assert always_means(said) is None


def test_exactly():
    assert exactly("faris", ["Abu Faris", "Faris \U0001f642"]) == 1 and exactly("Faris", ["Fāris", "Abu Faris"]) == 0
    assert exactly("Faris", ["Mr Faris", "Abu Faris"]) is None and exactly("Faris", ["Faris", "Faris"]) is None


@pytest.fixture
def house(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    m = brain.actions.messages
    m.contacts.notes = None
    m.contacts.path.write_text("- Zed: 079 555 0909\n", encoding="utf-8")
    m.whatsapp = m.chats.whatsapp = FakeWhatsApp(people=["Abu Faris", "Faris"])
    m.whatsapp.chats = [chat("Abu Faris", "hi"), chat("Faris", "hi")]
    (tmp_path / "hf").mkdir()
    h = Setup(tmp_path / "hf", on="").h
    h.runner = brain.actions
    brain.actions.hands_free = h
    brain.corrections.items.clear()
    return brain, m


def start(brain):
    return brain.actions.run(Plan(say="", actions=[Action("hands_free", "on", to="Faris")]))


def test_said_in_different_ways_it_is_kept_once(house):
    brain, m = house
    assert "Which" not in (asked := start(brain)) and "Faris could then talk to me" in asked
    brain.actions.moved_on()
    m.contacts.path.write_text("- Faris: 079 555 0101\n- Abu Faris: 079 555 0202\n", encoding="utf-8")
    for said in SAID:
        reply = brain.instant(said)
        assert reply.text == "Understood, sir. Faris is just Faris from now on, never Abu Faris, and I won't ask which." or "Stop" in said and "just Faris from now on" in reply.text
    assert len(brain.corrections.people()) == 1  # the newest takes the place of the others
    assert "Which" not in start(brain) and "Faris could then talk to me" in brain.actions.pending.question
    assert not m.whatsapp.sent


def test_said_to_his_question_it_is_the_answer_too(house):
    brain, m = house
    m.whatsapp.chats = [chat("Abu Faris", "hi"), chat("Faris K", "hi")]
    assert start(brain) == "Which Faris: Abu Faris or Faris K?"
    reply = brain.instant(SAID[0])
    assert reply.text.startswith("Understood, sir. Faris is just Faris") and "Faris K could then talk to me" in reply.text
    brain.actions.moved_on()
    assert "Faris K could then talk to me" in start(brain)


def test_it_can_be_taken_back_and_is_listed(house):
    brain, m = house
    m.whatsapp.chats = [chat("Abu Faris", "hi"), chat("Faris K", "hi")]
    start(brain)
    brain.instant(SAID[0])
    brain.actions.moved_on()
    assert "never Abu Faris" in brain.instant("What have I corrected?").text
    assert "Forgotten" in brain.instant("forget that").text
    assert start(brain).startswith("Which Faris")
    brain.instant(SAID[0])
    brain.actions.moved_on()
    assert brain.actions.right_names.forget("Faris") and start(brain).startswith("Which Faris")


def test_nobody_he_knows_is_left_to_a_model(house):
    assert house[0].corrections.means("Always use dark mode, never light mode") is None
    assert house[0].corrections.means("Just Zelda, never Old Zelda, remember that") is None


# ---------- everywhere he picks somebody ----------
def rule(right, *names):
    right.rules = lambda: [list(names)]
    return right


@pytest.mark.parametrize("people,to", [(["Abu Faris", "Faris"], "Faris"), (["Faris", "Faris Khalil", "Abu Faris"], "Faris")])
def test_a_message_goes_to_the_exact_name(tmp_path, people, to):
    r = make(tmp_path, whatsapp=FakeWhatsApp(people=people))
    assert say(r, "whatsapp", "Faris").startswith(f"To {to} on WhatsApp") and r.pending.allow == "" and not r.messages.whatsapp.sent


def test_what_they_said_for_good_beats_the_exact_name_and_one_other_choice(tmp_path):
    r = make(tmp_path, known="- Omar: 0791234567\n- Omar Khalil: 0790000005\n")
    rule(r.right_names, "Omar", "Omar Khalil", "Omar")
    assert say(r, "whatsapp", "Omar").startswith("To Omar Khalil")
    r.answer_pending("no, the other Omar")
    r.answer_pending("no")
    assert say(r, "whatsapp", "Omar").startswith("To Omar Khalil")


def test_whom_they_never_mean_is_not_taken_when_the_other_is_not_there(tmp_path):
    s = Setup(tmp_path, on="")
    s.app.people = ["Omar", "Omar H", "Omar Z"]
    s.app.chats = [chat(n, "hi") for n in s.app.people]
    rule(s.r.right_names, "Omar", "Omar Khalil", "Omar")
    assert say(s.r, "whatsapp", "Omar").startswith("Which Omar")
    s.r.moved_on()
    assert "Which Omar" in s.r.run(Plan(say="", actions=[Action("hands_free", "on", to="Omar")]))
    assert len(s.chats.find("Omar")[0]) == len(s.alerts._find("Omar")) == 3


def test_it_is_quick_and_stays_out_of_prompts(house):
    at = time.time()
    for many in ("ever again " * 20 + "ever aga", "always " * 40 + "?x", "just always only " * 14 + "9", "remember always " * 20 + "9"):
        always_means(many)
    assert time.time() - at < 1
    brain, m = house
    start(brain)
    m.contacts.path.write_text("- Faris: 079 555 0101\n", encoding="utf-8")
    brain.instant(SAID[0])
    assert brain.corrections.people() and "Abu Faris" not in brain.corrections.about()


def test_reading_a_chat_and_the_rest(tmp_path):
    s = Setup(tmp_path, on="")
    s.app.chats = [chat("Abu Faris", "hi"), chat("Faris K", "hi")]
    assert len(s.chats.find("Faris")[0]) == 2 and len(s.alerts._find("Faris")) == 2
    rule(s.r.right_names, "Faris", "Faris", "Abu Faris")
    assert [r["name"] for r in s.chats.find("Faris")[0]] == ["Faris K"] == [r["name"] for r in s.alerts._find("Faris")]


def test_an_email_still_asks_unless_they_said_it():
    names, people = RightNames(), [["faris@a.example", "Faris"], ["abu@a.example", "Abu Faris"]]
    assert names.best("email", "Faris", people) is None
    assert rule(names, "Faris", "Faris", "Abu Faris").best("email", "Faris", people) == 0
    assert names.best("email", "Faris", [people[1], ["x@b.example", "Faris Smith"]]) is None  # a stranger's name


@pytest.mark.parametrize("saved", ["- Faris Hourani: discord faris_h\n", "- Faris Hourani: 0791234567\n", ""])
def test_a_longer_name_in_the_contacts_does_not_bring_the_question_back(tmp_path, saved):
    """contacts.md may have someone in full and WhatsApp only the first name: then what was asked for is compared too."""
    s = Setup(tmp_path, on="")
    s.r.messages.contacts.path.write_text(saved, encoding="utf-8")
    s.app.chats, s.app.people = [chat("Faris", "hi"), chat("Abu Faris", "hi")], ["Faris", "Abu Faris"]
    assert "Faris could then talk to me" in s.r.run(Plan(say="", actions=[Action("hands_free", "on", to="Faris")]))
    s.r.moved_on()
    assert [r["name"] for r in s.chats.find("Faris")[0]] == ["Faris"] == [r["name"] for r in s.alerts._find("Faris")]
    assert "Which" not in say(s.r, "whatsapp", "Faris")


# ---------- as a model understood it ----------
def test_other_wordings_are_understood_by_the_model(tmp_path):
    got = meant("I'll go with Faris and not Abu Faris, without asking you.", skips_a_yes=True, name_said="Faris", name_means="Faris", name_never=["Abu Faris"])
    c, teacher = corrected(tmp_path, got)
    said = c.learn("From now on if I tell you Faris don't you dare come back with Abu Faris", [("Start hands-free for Faris", "Which Faris: Faris or Abu Faris?")])
    assert said == "Understood, Mohammed. Faris is just Faris from now on, never Abu Faris, and I won't ask which." and c.people() == [["Faris", "Faris", "Abu Faris"]]
    again, _ = corrected(tmp_path)
    assert again.people() == c.people()  # kept in the file


@pytest.mark.parametrize("means", ["Faris Stranger", "Zelda"])
def test_a_name_nobody_said_is_not_taken_from_the_model(tmp_path, means):
    c, _ = corrected(tmp_path, meant("", name_said=means.split()[0], name_means=means, ask="Who?"))
    assert "Who?" in c.learn(SAID[1]) and not c.people() and "Stranger" not in json.dumps(c.shareable())
