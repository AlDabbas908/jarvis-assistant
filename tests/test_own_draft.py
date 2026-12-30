"""A WhatsApp message of several lines goes in whole, and what Jarvis wrote himself never stays behind in the box of a chat."""
import pytest
from test_messages import CHROME, FakeWhatsApp, browser, make, say, site  # noqa: F401

from jarvis.conversation import hidden, shown
from jarvis.own_chrome import ChromeError
from jarvis.whatsapp import STATE, HalfWritten, _begins, _his, _in_box, _no_bullets

NAME = "Abbas Khalil"
LIST = "*What is left*\n- salts\n- 95 °C\n\n1. Start with \"part 5\"\n2. Then the graph\n> as you said\n\nTell me when it's done."


@pytest.mark.parametrize("box, text, same", [
    ("Test:\n\n1. one\n\n2. two\n\nEnd", "Test:\n1. one\n2. two\nEnd", True), ("Test:\n\n1. one\n\n2. 2. two\n\nEnd", "Test:\n1. one\n2. two\nEnd", False),
    ("Test:\n\n\u2022 one\n\n\u2022 two\n\n\n\n\nEnd", "Test:\n- one\n- two\n\nEnd", True), ("\u2022 one\n\n\u2022 * two", "* one\n* two", False),
    ("Test\n\n\u3000 one\n\nEnd", "Test\n> one\nEnd", True), ("*Test*\n\n*one:* two _three_", "*Test*\n*one:* two _three_", True), ("one\n\ntwo", "one\ntwo", True),
    ("\u2022 one", "one", False), ("one", "- one", False), ("1. one\n\n2. two", "1. one\n3. two", False), ("half a thought", "a thought", False), ("a - b", "a - b", True), ("-5 degrees", "- 5 degrees", False), ("", "hi", False),
])
def test_what_the_box_draws_its_own_way_is_still_the_same_text(box, text, same):
    assert _in_box(box, text) == same


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
@pytest.mark.parametrize("page", ["lists", "list"])  # the second takes no paste, so it is typed
def test_a_list_goes_whole_and_as_one_message(tmp_path, site, page):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/{page}")
    text = LIST if page == "lists" else "One line\n\nand another"
    assert w.send_to(NAME, text) == "delivered"
    assert len(site[1]) == 1 and _in_box(site[1][0][1], text)


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_what_did_not_go_is_taken_out_again(tmp_path, site):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/swallows")
    seen = []
    take_back = w._take_back
    w._take_back = lambda page, name, words: (seen.append(page.eval(STATE)["box"]), seen.append(take_back(page, name, words)), seen.append(page.eval(STATE)["flat"]))[1]
    with pytest.raises(ChromeError, match="something else in that WhatsApp chat's box"):
        w.send_to(NAME, LIST)
    assert "salts" in seen[0] and seen[1:] == [True, ""] and not site[1]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_what_someone_else_wrote_goes_only_when_they_agreed_to_those_very_words(tmp_path, site):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/draft")
    file = tmp_path / "Notes.txt"
    file.write_text("x")
    for send in (lambda: w.send_to(NAME, "See you at six"), lambda: w.send_file_to(NAME, file)):
        with pytest.raises(HalfWritten) as e:
            send()
        assert e.value.words.strip() == "half a thought" and not site[1]
    w.may_clear(HalfWritten(NAME, "other words"))
    with pytest.raises(HalfWritten):
        w.send_to(NAME, "See you at six")
    w.may_clear(e.value)
    assert w.send_to(NAME, "See you at six") == "delivered"
    assert [t.strip() for _, t in site[1]] == ["See you at six"]


class InTheWay(FakeWhatsApp):
    left = "I have checked it.\n\n2. 2. The graph"

    def may_clear(self, left):
        self.cleared = left.words if left else ""
        self.agreed = getattr(self, "agreed", 0) + bool(left)

    def send_to(self, name, text, still=None):
        if getattr(self, "cleared", "") != self.left:
            raise HalfWritten(name, self.left)
        return super().send_to(name, text)


def test_he_says_what_is_in_the_way_and_asks(tmp_path):
    app = InTheWay(people=["Omar"])
    r = make(tmp_path, whatsapp=app)
    say(r, "whatsapp", "Omar")
    said = r.answer_pending("yes")
    assert "2. 2. The graph" in shown(said) and "Omar" in said and "throw that away and send yours?" in said and "The graph" not in hidden(said) + r.pending.question and not app.sent
    r.answer_pending("yes")
    assert len(app.sent) == 1 and app.sent[0][0] == "Omar"


def test_a_no_leaves_it_there(tmp_path):
    app = InTheWay(people=["Omar"])
    r = make(tmp_path, whatsapp=app)
    say(r, "whatsapp", "Omar")
    r.answer_pending("yes")
    r.answer_pending("no")
    assert not app.sent and not hasattr(app, "agreed") and not r.awaiting()


def asked(tmp_path, app=None):
    app = app or InTheWay(people=["Omar"])
    r = make(tmp_path, whatsapp=app)
    say(r, "whatsapp", "Omar")
    r.answer_pending("yes")
    return app, r


@pytest.mark.parametrize("said, goes", [
    ("yes", True), ("Yes, throw it away.", True), ("throw that away", True), ("yes, throw that away and send mine", True), ("send mine", True), ("send yours", True),
    ("delete it and send mine", True), ("go ahead", True), ("send that", False), ("yes, send that", False), ("send both", False), ("send the old one", False), ("don't throw it away", False),
    ("no", False), ("what's the weather?", False),
])
def test_what_counts_as_a_yes_to_throwing_it_away(tmp_path, said, goes):
    app, r = asked(tmp_path)
    r.answer_pending(said)
    assert bool(app.sent) == goes == hasattr(app, "agreed")
    if goes:
        assert app.cleared == ""  # that yes was for this message alone
    if "send" in said and not goes:
        assert "throw that away" in r.pending.question  # not guessed at, but asked again


def test_a_yes_from_before_the_question_is_none(tmp_path):
    app, r = asked(tmp_path)
    assert r.pending.message_source and r.pending.whom
    r.received_at = r.pending.message_source[1] - 5
    r.answer_pending("send it")
    assert not app.sent and not hasattr(app, "agreed")


def test_a_long_one_says_how_long_it_is(tmp_path):
    class Long(InTheWay):
        left = "word " * 300
    _, r = asked(tmp_path, Long(people=["Omar"]))
    assert "300 words in all" in r.pending.whole


@pytest.mark.parametrize("box, text, his", [
    ("Test\n\n1. one\n\n2. 2. two\n\n3. End", "Test\n1. one\n2. two\nEnd", True), ("Test\n\n1. one", "Test\n1. one\n2. two", True), ("\u2022 one\n\n\u2022 ", "- one\n- two", True),
    ("hi there", "hi there Omar", True), ("onetwoonetwo", "one two", True), ("my own words Test", "Test", False), ("Test and mine", "Test", False), ("mine", "- one", False), ("x", "", False),
])
def test_only_what_is_his_is_taken_out(box, text, his):
    assert _his(box, text) == his


@pytest.mark.parametrize("text, shown_as", [("Mon \u2022 Tue at six", "Mon \u2022 Tue at six"), ("a\n- b \u2022 c", "a\n\u2022 b \u2022 c"), ("*Hi*\n1. one\n2. two", "Hi\none\ntwo"), ("- one\n1. two", "one\n1. two")])
def test_a_sent_list_is_found_however_the_chat_draws_it(text, shown_as):
    assert any(s in _no_bullets(shown_as) for s in _begins(text))


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_what_he_left_there_himself_is_cleared_without_a_question(tmp_path, site):  # noqa: F811
    drafts = tmp_path / "drafts.json"
    w = browser(tmp_path, f"{site[0]}/draft", drafts=drafts)
    w._writing("Somebody Else", "half a thought")  # written for another is no leave to clear it here
    w._writing(NAME, "half a thou")  # nor is a part
    with pytest.raises(HalfWritten):
        w.send_to(NAME, "See you at six")
    w._writing(NAME, "- half a thought")
    assert "thought" not in drafts.read_text()
    assert w.send_to(NAME, "See you at six") == "delivered" and [t.strip() for _, t in site[1]] == ["See you at six"]
    assert len(w._drafts()) == 2  # neither the old nor the new one


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_what_enter_did_not_send_is_said_and_taken_out(tmp_path, site):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/lists", drafts=tmp_path / "drafts.json", gone_seconds=0.5)
    key = w._key
    w._key = lambda page, k, *a, **more: None if k == "Enter" else key(page, k, *a, **more)
    with pytest.raises(ChromeError, match="nothing was sent"):
        w.send_to(NAME, LIST)
    assert not site[1] and not w._drafts()


def test_a_broken_note_of_drafts_stops_nothing(tmp_path):
    from jarvis.whatsapp import WhatsApp
    f = tmp_path / "drafts.json"
    for bad in ("", "[]", "no json", '{"a": "b"}'):
        f.write_text(bad)
        w = WhatsApp(None, drafts=f)
        w._writing(NAME, "hi")
        assert len(w._drafts()) == 1
    assert WhatsApp(None)._drafts() == {}
