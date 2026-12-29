"""The same recipient choice at the PC, over the phone and through the other computer. All stand-ins."""
import pytest
import together
from test_messages import make, say
from test_other_computer import answers
from test_phone import ask, jarvis, words
from test_screen_share import answer, room
from test_shared import World

from jarvis.conversation import shown
from jarvis.right_name import RightNames

REQUEST = "Message Omar on WhatsApp that practice is on"
BOOK = "- Omar Haddad: 079 555 0101\n- Omar Khalil: 079 555 0202\n"


@pytest.mark.parametrize("service", ["chatgpt", "claude"])
def test_no_model_needed_even_among_all_the_other_features(tmp_path, monkeypatch, service):
    brain, _ = together.everything(tmp_path, monkeypatch, only=service)
    sent = together.two_omars(brain)
    assert "Which Omar" in together.owner(brain, REQUEST)
    assert "Omar Haddad" in together.owner(brain, "Haddad")
    assert "Omar Khalil" in together.owner(brain, "the other Omar") and not sent
    together.owner(brain, "yes")
    assert sent == [("962795550202", "Practice is on")]
    assert "Omar Haddad" in together.owner(brain, "no, the other Omar")
    together.owner(brain, "no")
    assert len(sent) == 1


@pytest.mark.parametrize("text", ["what's the time", "open Spotify", "remind me to call Khalil at 6", "play the other song"])
def test_fresh_requests_keep_their_route(tmp_path, monkeypatch, text):
    routes = []
    for before in (False, True):
        root = tmp_path / str(before)
        root.mkdir()
        brain, _ = together.everything(root, monkeypatch)
        sent = together.two_omars(brain)
        if before:
            assert "Which Omar" in together.owner(brain, REQUEST)
        routes.append(together.owner(brain, text).partition(":")[0])
        assert not sent and not brain.actions.right_names.kept
    assert routes[0] == routes[1]


def test_only_the_paired_phone_can_choose_and_approve(jarvis):
    sent = together.two_omars(jarvis.brain)
    assert "Which Omar" in words(jarvis.say(REQUEST))[0]
    assert ask(jarvis.brain.phone, "POST", "/api/say", {"text": "Khalil"})[0] == 401
    assert "Omar Haddad" in words(jarvis.say("Haddad"))[0]
    assert ask(jarvis.brain.phone, "POST", "/api/say", {"text": "yes"}, **jarvis.key, Origin=None)[0] == 403
    assert not sent
    jarvis.say("yes")
    jarvis.say("yes")
    assert sent == [("962795550101", "Practice is on")]


def test_from_the_other_computer_questions_stay_private_and_require_yes(answers):
    sent = together.two_omars(answers.brain)
    result = answers.do(REQUEST)
    assert result["asking"] and result["private"] and "Which Omar" in result["said"]
    result = answers.do("Khalil")
    assert result["asking"] and result["private"] and "Omar Khalil" in result["said"] and not sent
    answers.do("yes")
    assert sent == [("962795550202", "Practice is on")]


def test_a_shared_memory_does_not_share_the_address_book_or_choice(tmp_path):
    world = World(tmp_path)
    world.link()
    path = world.pc.root / ".jarvis_right_names.json"
    names = [["Omar Haddad", "962795550101"], ["Omar Khalil", "962795550202"]]
    RightNames(path).learn("whatsapp", "Omar", names, 1, "Omar Khalil")
    world.go(12)
    assert RightNames(path).best("whatsapp", "Omar", names) == 1
    assert not (world.mac.root / path.name).exists()
    for folder in (world.pc.shared.folder, world.mac.shared.folder):
        for f in folder.rglob("*.json"):
            assert "Khalil" not in f.read_text() and "962795550202" not in f.read_text()


def test_sharing_the_screen_keeps_the_choice_from_guests(room, tmp_path):
    from test_later import Desk

    room.share.start()
    desk = Desk(tmp_path, known=BOOK)
    question = desk.tell(REQUEST)
    assert "Khalil" in shown(question)
    said, entry = answer(room, REQUEST, question, local="message")
    assert "Khalil" not in said and "Khalil" not in str(entry) and not desk.sent


def test_an_identified_other_voice_cannot_confirm(tmp_path, monkeypatch):
    from test_my_voice import loop

    r = make(tmp_path, known=BOOK)
    say(r, "whatsapp", "Omar")
    r.answer_pending("Khalil")
    loop(monkeypatch, ["yes"], ["other"], actions=r, one_breath=[True])
    assert not r.messages.whatsapp.sent
