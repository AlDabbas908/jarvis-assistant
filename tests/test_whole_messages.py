"""No part of a WhatsApp message may pass for all of it. It was cut three times, each time in another place (26, 30 December), so every way one is handed on is tried here
with a long one, and a new one that takes a slice is found."""
import re
from datetime import datetime
from pathlib import Path

import pytest
from test_hands_free import Setup, lets_go
from test_messages import CHROME, FakeWhatsApp, browser, chat, make, site  # noqa: F401

from jarvis import chats, gather, get_answer, hands_free_words, people, replies
from jarvis.conversation import CUT, cut, fit, whole

LONG = "Method: " + "pour the acid into the flask and wait. " * 160 + "Do three trials ZEBRA"
NOW = datetime(2026, 12, 30, 7, 6)


def m(text=LONG, mine=False, **more):
    return {"id": "1", "mine": mine, "who": "" if mine else "Omar", "at": "7:06 AM", "text": text, "status": "", **more}


def question(message):
    q = get_answer.Question("Omar", "the method", [])
    q.talk = [message]
    return "\n".join(q.lines())


def question_from_the_list(message):
    q = get_answer.Question("Omar", "the method", [])
    q.fresh = [whole(message)]
    return "\n".join(q.lines())


def guest(message):
    g = gather.Guest("Omar")
    g.talk = [message]
    return "\n".join(g.lines())


WAYS = {
    "a question about a chat": lambda x: chats.question_prompt("what's the method", "", "Mohammed", "Omar", False, [x], []),
    "summed up": lambda x: chats.gist_prompt("Mohammed", [("Omar", False, [("Omar", whole(x))])]),
    "a reply": lambda x: "\n".join(replies.Talk("whatsapp", "Omar", [x]).lines()),
    "an answer he waits for": question,
    "the same, from the list": question_from_the_list,
    "finding a time": guest,
    "before seeing someone": lambda x: people.brief_prompt("Mohammed", "Omar", [people.Line(False, whole(x), "today")], NOW),
    "hands-free": lambda x: hands_free_words.shown_log([{"at": NOW.isoformat(), "who": "friend", "what": whole(x)}], "Omar", "Jarvis", "Mohammed"),
}


@pytest.mark.parametrize("way", WAYS)
def test_a_long_message_gets_there_whole(way):
    said = WAYS[way](m())
    assert "ZEBRA" in said and said.count("pour the acid") == 160 and CUT not in said.split("Method:")[1]


@pytest.mark.parametrize("way", WAYS)
def test_a_part_of_one_never_passes_for_all_of_it(way):
    assert CUT in WAYS[way](m(LONG[:3000], long=True)).split("Method:")[1]


def test_only_older_ones_give_way_and_they_say_so():
    old, new = "a " * 3000, "b " * 3000
    got = fit([old, old, new], 7000)
    assert got[2] == new and all(t.endswith(CUT) for t in got[:2]) and fit([]) == [] and fit(["x"]) == ["x"]
    assert cut("abc", 5) == "abc"


@pytest.mark.parametrize("file", ["chats", "alerts", "busy_replies", "chat_files", "gather", "get_answer", "people", "replies", "hands_free", "hands_free_words", "errands", "voice_messages"])
def test_nothing_takes_a_slice_of_a_message(file):
    """conversation.whole and fit are for that. A slice says nothing of what it left out."""
    code = (Path(chats.__file__).parent / f"{file}.py").read_text(encoding="utf-8")
    assert not re.findall(r"""(?:(?:\bm|\br|\brow|\bx)\[["'](?:text|last|what)["']\]|\bt\.split\(\)\)|\.text(?:\.split\(\)\))?)(?:\.split\(\)\))?\[:\w+\]""", code)


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_one_that_does_not_unfold_comes_from_what_the_page_keeps(tmp_path, site, capsys):  # noqa: F811
    from jarvis.messages import named

    w = browser(tmp_path, f"{site[0]}/keeps_all")
    try:
        got = w.read(w.look(["Abbas"], named)[1][0], lambda ids: len(ids) >= 20)
    finally:
        w.chrome.let_go()
    long = [x for x in got if "long long" in x["text"] and x["id"] != "25"]
    assert len(long) >= 5 and all(x["text"].endswith(" the end") and x["text"].count("long ") == 400 and not x.get("long") for x in long)
    assert [x["text"] for x in got if x["id"] == "40"] == ["Number 40\n1. first\n2. second"]  # the page draws a list without its numbers
    assert "wouldn't unfold" not in capsys.readouterr().out


# ---------- hands-free, from the chat to the model and the job ----------
@pytest.mark.parametrize("called", [True, False])
def test_hands_free_gets_all_of_it(tmp_path, called):
    s = Setup(tmp_path)
    if called:
        s.writes("Jarvis, " + LONG)
    else:
        lets_go(s, LONG)
    assert "ZEBRA" in s.prompts[0].split("THE NEW MESSAGES")[1] and any(x["what"].endswith("ZEBRA") for x in s.p["log"])
    s.answers = [{"kind": "work", "task": "x" * 5000, "files": []}]
    s.writes("Jarvis, write that up")
    assert s.jobs[0][0] == "x" * 5000 and "ZEBRA" in s.jobs[0][2]["before"]


def test_hands_free_starts_no_job_on_a_part(tmp_path):
    s = Setup(tmp_path)
    s.answers = [{"kind": "work", "task": "Write it up", "files": []}]
    s.writes("Jarvis, " + LONG[:3000], long=True)
    assert not s.jobs and "part of your message" in s.sent[-1] and CUT in s.prompts[0].split("THE NEW MESSAGES")[1]


def test_a_skill_is_never_run_on_less_than_they_wrote(tmp_path):
    s = Setup(tmp_path)
    s.answers = [{"kind": "ask", "ask": {"kind": "skill", "what": "grade my IA", "start": "", "minutes": 0}}]
    s.writes("Jarvis, " + LONG)
    assert not s.p["asks"] and "too long for me to read out" in s.sent[-1]


# ---------- what the user hears ----------
def heard(tmp_path, message, kind=""):
    app = FakeWhatsApp(people=["Omar"])
    app.chats, app.messages = [chat("Omar", "x")], [message]
    r = make(tmp_path, whatsapp=app)
    c = chats.Chats(r.messages)
    return c._tell({**app.chats[0], "unread": 0}, kind, [message])[1]


def test_he_says_what_he_does_not_have(tmp_path):
    assert "wouldn't show me all of that" in heard(tmp_path, m("Bring the " * 200, long=True), "words")
    assert "wouldn't show me" not in heard(tmp_path, m("Bring the balls"), "words")


def test_what_he_tells_in_short_says_that_there_is_more(tmp_path):
    from jarvis.hands_free_words import said_short

    assert "more of that one in the chat" in said_short("word " * 100, 200) and "more of" not in said_short("a word", 200) and "more of" in said_short(f"a word {CUT}", 200)
    s = Setup(tmp_path)
    s.answers = [{"for_me": False}]
    lets_go(s, LONG)
    assert "more of that one in the chat" in s.h.due()


def test_word_for_word_is_every_word(tmp_path):
    text = "pour the acid. " * 200 + "ZEBRA"
    assert "ZEBRA" in heard(tmp_path, m(text), "words")
    assert "The rest of that one is on your display" in heard(tmp_path, m(text), "last")
