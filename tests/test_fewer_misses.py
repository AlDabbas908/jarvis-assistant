"""The everyday benchmark stays fresh. These checks never need a sign-in."""
import ast
import re
from pathlib import Path

import pytest

from live_everyday import CASES, HISTORY
from test_app_manager import brain, say  # noqa: F401

from jarvis import abilities, ask_page, follow_step, reckon, show_how


def test_sixty_new_requests():
    def words(s):
        return " ".join(re.findall(r"\w+", s.casefold()))

    old = set()
    for name in ("live_newcomer", "messy_talks", "test_messy_day", "test_messy_new"):
        code = Path(__file__).with_name(name + ".py").read_text(encoding="utf-8")
        old.update(words(node.value) for node in ast.walk(ast.parse(code))
                   if isinstance(node, ast.Constant) and isinstance(node.value, str))
    requests = {words(said) for said, _, _ in CASES.values()}
    assert len(CASES) == len(requests) == 60
    assert not requests & old
    assert HISTORY.keys() <= CASES.keys()
    for _, want, never in CASES.values():
        re.compile(want)
        re.compile(never)


@pytest.mark.parametrize("request_text, result", [
    ("quick one, 19 times 6", "114."), ("hang on, 21.35 minus 8.60 is what?", "12.75."),
    ("What does 37 + 25 equal?", "62."), ("what do you get for seven times six", "42."),
    ("two thirds of 90 is how much", "60."), ("three quarters of 80", "60."),
    ("what's 39 divided by zero?", "You can't divide by zero."),
])
def test_plain_calculations_answer_first(brain, request_text, result):
    assert brain.instant(request_text).text == result


@pytest.mark.parametrize("text", [
    "hint only for 42 times 5", "help me practise 6 + 4", "3 plus 4 and send that to someone",
    "don't tell me 13 times 2", "what does 24/7 mean", "what's 9/11", "add 3 to my timer",
])
def test_not_a_plain_sum(text):
    assert reckon.answer(text) is None


@pytest.mark.parametrize("text, name, then_open", [
    ("download Chrome", "chrome", False), ("would you download Firefox for me", "firefox", False),
    ("hey download steam", "steam", False), ("download VLC then launch it, would you", "vlc", True),
    ("uh will you download google chrome on my laptop", "google chrome", False),
])
def test_app_names_survive_rewording(brain, text, name, then_open):
    assert brain.apps.understand(text) == ("install", [name], then_open)


def test_download_is_only_an_offer(brain):
    offer = say(brain, "could you download Chrome please")
    assert offer.text.startswith("I found Google Chrome") and offer.text.endswith("Shall I install it?")
    assert not brain.apps.installer.did
    say(brain, "no")
    assert not brain.apps.installer.did
    say(brain, "download chrome")
    say(brain, "yes")
    assert brain.apps.installer.did == [("install", "Google.Chrome")]


@pytest.mark.parametrize("text", [
    "download the attachment", "download my photos", "download my code", "download the latest report",
    "where can I download chrome", "don't download Chrome", "download Chrome and delete the file",
    "tell me when my Steam download finishes", "download Chrome but don't install it",
])
def test_download_has_other_meanings(brain, text):
    assert brain.apps.understand(text) is None


def test_the_model_cannot_substitute_a_sample_app():
    answer = '{"asked":true,"known":"Install OBS"}'
    assert abilities.checked("download Firefox", "Download Firefox", answer) == ["Download Firefox"]
    assert not abilities.offered("download Firefox", "Download Firefox", answer)
    assert "Install OBS" in abilities.checked("can you get OBS please", "Get OBS", answer)


@pytest.mark.parametrize("request_text, actions, expected", [
    ("do step one for me", "Step one, open Settings. Step two, open Calculator.", "Settings"),
    ("can you do step 1 please", "1. Open File Explorer. 2. Find the folder.", "File Explorer"),
    ("yeah go ahead and do the first bit for me", "First, open Settings. Then choose Accessibility.", "Settings"),
    ("do the second step", "First open File Explorer. Second, open Calculator.", "Calculator"),
])
def test_only_the_step_requested(brain, request_text, actions, expected):
    brain.history.append(("How can I do that?", actions))
    brain.instant(request_text)
    assert brain.actions.pc.calls == [("open", expected)]
    assert brain.history[-1][0] == request_text


def test_no_step_to_refer_to(brain):
    assert "?" in brain.instant("do the first step please").text
    assert not brain.actions.pc.calls


def test_a_step_number_cannot_confirm_an_installation(brain):
    say(brain, "install Chrome")
    brain.instant("do step one for me")
    assert not brain.apps.installer.did


@pytest.mark.parametrize("text", ["don't do step one", "describe step two please", "step one is wrong",
                                   "do step 1 and send it", "do the first step of connecting my phone for me"])
def test_no_unrequested_step(text):
    assert follow_step.number(text) is None


@pytest.mark.parametrize("reply", [
    "Step one, open Settings and change the password.", "First, open https://example.com.",
    "Step one, install Chrome.", "First, delete the message.", "Open Command Prompt.",
    "First, open Settings.exe.", "First, open Settings or Calculator.", "First, open Settings. First, open Calculator.",
])
def test_never_replay_a_previous_answer(reply):
    assert follow_step.opening(1, [("How can I do that?", reply)]) is None


def test_an_inline_list_does_not_mean_the_page_in_front():
    assert not ask_page.understand("sort these by length, dog, toad, butterfly")
    assert not ask_page.understand("rank these by size: Mars, Earth, Jupiter")
    assert ask_page.understand("rank these laptops by price")
    assert ask_page.understand("compare these laptops on this page by battery, price, and size")


def test_asking_which_keys_to_press_does_not_consult_the_screen():
    assert not show_how.starts("what should I press to search for text in a document")
    assert not show_how.starts("what do I press to paste")
    assert show_how.starts("where do I click to paste")
    assert show_how.starts("what should I press to save this here")


@pytest.mark.parametrize("question", ["Which steps were in the email?", "How does this page say to fix it?", "Which instructions are in the file?"])
def test_prior_content_never_becomes_a_step(brain, question):
    brain.history.append((question, "First, open Settings."))
    assert "Which instructions" in brain.instant("do step one for me").text
    assert not brain.actions.pc.calls


def test_download_requires_explicit_local_install_consent(brain, monkeypatch):
    say(brain, "download Chrome")
    assert not brain.actions.pending.allow and brain.actions.pending.themselves
    brain.instant("send it")
    assert not brain.apps.installer.did
    say(brain, "download Chrome")
    monkeypatch.setattr(brain.actions, "_locked", lambda: True)
    brain.instant("yes")
    assert not brain.apps.installer.did


def test_a_named_app_cannot_become_a_bulk_or_different_install():
    for wrong in ("Update all my apps", "Install OBS"):
        candidate = '{"asked":true,"known":"' + wrong + '"}'
        assert not abilities.checked("download Firefox", wrong, candidate)
        assert not abilities.offered("download Firefox", wrong, candidate)


def test_app_lookup_without_a_ready_callback_has_a_deadline(brain, monkeypatch):
    import threading
    original = threading.Event.wait
    gate = threading.Event()

    def wait(event, timeout=None):
        if timeout == 60:
            return False
        return original(event, timeout)
    monkeypatch.setattr(threading.Event, "wait", wait)
    brain.apps.ready = None
    try:
        assert "too long" in brain.apps._work(lambda: gate.wait(5), lambda *a: pytest.fail("late offer"), "waiting")
    finally:
        gate.set()
