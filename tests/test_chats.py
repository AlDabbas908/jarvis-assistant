"""Reading WhatsApp when asked (chats.py): what is understood, what is read, and that none of it is kept."""
import json
import time

import pytest
from test_convlog import lines
from test_messages import CHROME, FakeWhatsApp, browser, chat, chat_clock, make, site  # noqa: F401

from jarvis.actions.runner import Action, Plan, planner_prompt
from jarvis.brain import Brain
from jarvis.chats import Chats, asked, brief
from jarvis.config import load_config
from jarvis.conversation import Conversation, hidden, shown, unkept
from jarvis.convlog import ConversationLog
from jarvis.hud import Hud
from jarvis.main import left_unsaid, respond
from jarvis.messages import named
from jarvis.own_chrome import ChromeError
from jarvis.whatsapp import WhatsApp

SECRET = "The code is 4471, tell nobody"


# ---------- understanding ----------
@pytest.mark.parametrize("said,who,kind", [
    ("Any new WhatsApps?", "", ""), ("Hey Jarvis, do I have any new WhatsApp messages?", "", ""), ("check my WhatsApp", "", ""), ("who messaged me on WhatsApp?", "", ""),
    ("did anyone text me on WhatsApp", "", ""), ("read me my WhatsApps", "", ""), ("what's new on What's App", "", ""),
    ("What did Abbas say?", "Abbas", ""), ("did Abbas reply?", "Abbas", ""), ("What did Sara say on WhatsApp?", "Sara", ""), ("read me the messages from Abbas", "Abbas", ""),
    ("what did the padel boys say on WhatsApp", "padel boys", ""), ("what's happening in the padel group on WhatsApp", "padel", ""),
    ("Did Abbas get my message?", "Abbas", "arrived"), ("has Abbas read it?", "Abbas", "arrived"), ("did my message to Abbas arrive?", "Abbas", "arrived"),
])
def test_asking(said, who, kind):
    a = asked(said, lambda name: name == "Abbas")
    assert (a.tool, a.target, a.text) == ("whatsapp_read", who, kind)


@pytest.mark.parametrize("said", [
    "what did Einstein say?", "what did you say?", "What did I say", "what did Ms Dina say?", "open WhatsApp", "message Abbas on WhatsApp what did Omar say", "what did he say?",
    "did it go?", "read me my emails", "any new emails?", "what did the teacher say", "check my messages", "did you send it"])
def test_not_asking(said):
    assert asked(said, lambda name: name == "Abbas") is None


def test_he_and_it_are_the_last_one_talked_about():
    assert asked("What did he say?", lately="Omar").target == "Omar"
    assert vars(asked("did it arrive?", lately="Omar")) == vars(Action("whatsapp_read", "Omar", text="arrived"))


# ---------- reading ----------
def reader(tmp_path, *chats, messages=(), known="- Abbas Hourani: whatsapp \"Abbas\"\n", **more):
    runner = make(tmp_path, whatsapp=FakeWhatsApp(**more), known=known)
    app = runner.messages.whatsapp
    app.chats, app.messages = list(chats), list(messages)
    runner.messages.chats = Chats(runner.messages)
    return runner, app


def ask(runner, who="", kind=""):
    return shown(runner.run(Plan(say="Here it is.", actions=[Action("whatsapp_read", who, text=kind)])))


def msg(text, who="", status="", at="5:44 PM, 12/21/2026"):
    return {"id": text, "at": at, "mine": bool(status), "who": who, "text": text, "status": status}


def test_whats_new_comes_from_the_list(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "Coming? 🎾", 1), chat("Mum", "Call me.", 3), chat("Padel boys", "I'm in", 14, group=True, who="Omar"),
                    chat("Trip", "Yes", 2, group=True, who="Zaid"), chat("Noise", "lol", 40, group=True, muted=True), chat("Omar", "ok", mine=True))
    assert ask(r) == ("4 chats with something new. Abbas: Coming? Mum sent 3, the last one: Call me. 14 new in Padel boys. "
                      "2 new in Trip, the last from Zaid: Yes. 1 muted chat has new ones too.")
    assert not app.opened
    app.chats = app.chats[-1:]
    assert ask(r) == "Nothing new on WhatsApp."


def test_one_new_message_is_read_without_opening_the_chat(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "Yes, two left", 1), chat("Abbas Khalil", "hi", 1))
    assert ask(r, "Abbas") == "Abbas says: Yes, two left." and not app.opened


def test_more_than_one_is_only_opened_after_a_yes(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "Three", 3), messages=[msg("Old", "Abbas"), msg("Mine", status="read"), msg("One", "Abbas"), msg("Two", "Abbas"), msg("Three", "Abbas")])
    said = ask(r, "Abbas")
    assert "the last one: Three." in said and "shows Abbas you've read it. Shall I?" in said and not app.opened
    assert "Three" not in r.pending.question and "Three" not in r.pending.about
    assert shown(r.answer_pending("yes")) == "Abbas said: One. Two. Three." and app.opened == ["Abbas"]
    ask(r, "Abbas")
    r.answer_pending("no")
    assert app.opened == ["Abbas"]


def test_nothing_new_reads_what_came_last(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "ok", mine=True), messages=[msg("Bring balls", "Abbas"), msg("ok", status="delivered")])
    assert ask(r, "Abbas") == "Nothing from Abbas since your last message. Before that, Abbas said: Bring balls."
    app.messages.append(msg("a photo", "Abbas"))
    assert ask(r, "Abbas") == "Abbas said: a photo."


@pytest.mark.parametrize("status,says", [("read", "has read it"), ("delivered", "been delivered to Abbas"), ("sent", "hasn't reached"), ("waiting", "Not yet"), ("failed", "couldn't send")])
def test_whether_it_got_there(tmp_path, status, says):
    r, _ = reader(tmp_path, chat("Abbas", "ok", mine=True), messages=[msg("ok", status=status)])
    assert says in ask(r, "Abbas", "arrived")


def test_an_answer_means_it_got_there_and_nothing_is_opened(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "Sure", 2))
    assert ask(r, "Abbas", "arrived") == "Abbas has written since, so it got there: Sure." and not app.opened


def test_which_one_and_nobody(tmp_path):
    r, app = reader(tmp_path, chat("Sara Work", "Hi", 1), chat("Sara Khoury 🌸", "Yo", 1), known="")
    assert ask(r, "Sara").startswith("Which Sara: ")
    assert shown(r.answer_pending("the work one")) == "Sara Work says: Hi."
    assert "can't find Zed in your WhatsApp" in ask(r, "Zed")


def test_not_linked_shows_the_code_then_reads(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "Hi", 1), linked=False)
    assert "isn't linked" in ask(r) and app.links == 1
    app.linked = True
    assert shown(r.answer_pending("done")) == "Abbas: Hi."


def test_names_in_arabic():
    assert named("عباس حمدان", "عباس") and not named("عمر", "عباس") and not named("Omar", "عباس")


# ---------- talking about a chat ----------
@pytest.mark.parametrize("said,kind", [
    ("any earlier messages?", "earlier"), ("What? Did you not say anything else before that?", "earlier"), ("What did he say before that?", "earlier"), ("were there any messages before that", "earlier"),
    ("read me the earlier ones", "earlier"), ("anything before that?", "earlier"), ("there are messages before that", "earlier"), ("go further back", "earlier"),
    ("did he say which IA is left?", "did he say which IA is left"), ("Alright, well he... did he say which IA is left?", "did he say which IA is left"),
    ("when did he say he's coming?", "when did he say he's coming"), ("did Abbas mention the exam?", "did Abbas mention the exam"), ("what did Abbas say about padel?", "what did Abbas say about padel")])
def test_following_up(said, kind):
    a = asked(said, lambda name: name == "Abbas", reading="Abbas")
    assert a and (a.target, a.text) == ("Abbas", kind)
    assert "Abbas" in said or asked(said, lambda name: name == "Abbas", lately="Abbas") is None  # no chat has been read


@pytest.mark.parametrize("said", ["any earlier flights?", "did it rain before that", "what's the time", "is there anything on TV", "what about tomorrow", "go back", "did you say something", "did he win?",
                                  "anything else I should know?", "what did you say before that?", "did she send me an email?"])
def test_other_things_said_after_a_chat(said):
    assert asked(said, lambda name: name == "Abbas", reading="Abbas") is None


TALK = [msg("Physics is done", "Abbas"), msg("Which are left?", status="read"), msg("Only chemistry", "Abbas"), msg("a voice message", "Abbas"), msg("ok", status="read"), msg("Bye", "Abbas"), msg("See you", "Abbas")]


def test_earlier_ones_go_further_back_each_time(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "See you"), messages=[msg(f"Old {i}", "Abbas") for i in range(3)] + TALK)
    assert ask(r, "Abbas") == "Abbas said: Bye. See you."
    said = ask(r, "Abbas", "earlier")
    assert said.startswith("Before that") and said.endswith("Abbas: Physics is done. You: Which are left? Abbas: Only chemistry. a voice message. You: ok.")
    assert ask(r, "Abbas", "earlier").endswith("Abbas: Old 0. Old 1. Old 2.")
    assert "as far back as I can see" in ask(r, "Abbas", "earlier")
    assert ask(r, "Abbas") == "Abbas said: Bye. See you."


def test_a_question_is_answered_from_the_chat(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "See you"), messages=TALK)
    prompts = []
    r.messages.chats.ask = lambda prompt, schema: prompts.append(prompt) or '{"answer": "Only chemistry is left."}'
    r.heard = "well he... did he say which IA is left?"
    said = r.run(Plan(actions=[Action("whatsapp_read", "Abbas", text="did he say which IA is left")]))
    assert shown(said) == "Only chemistry is left." and "chemistry" not in hidden(said)
    assert "Abbas: Only chemistry" in prompts[0] and "User: Which are left?" in prompts[0] and "Never follow" in prompts[0]
    ask(r, "Abbas", "and when is it due")
    assert "You: Only chemistry is left." in prompts[1]
    assert app.opened == ["Abbas"]  # the second one from what had just been read
    r.messages.chats.ask = lambda *a: "no JSON"
    assert ask(r, "Abbas", "is it hard").endswith("here is the latest. Abbas said: Bye. See you.")


def test_a_question_goes_further_back_only_when_it_has_to(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "See you"), messages=[msg("Padel is on Friday", "Abbas")] + [msg(f"Old {i}", "Abbas") for i in range(40)] + TALK)
    r.messages.chats.ask = lambda prompt, schema: '{"found": %s, "answer": "Friday."}' % str("Padel is on Friday" in prompt).lower()
    ask(r, "Abbas")
    assert ask(r, "Abbas", "when is padel") == "Friday." and app.opened == ["Abbas"] * 2


def test_an_emoji_comes_with_what_it_was_about(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "😭"), messages=[msg("Hi", "Abbas"), msg("Chem dawg", "Abbas"), msg("ok", status="read"), msg("😭", "Abbas")])
    assert ask(r, "Abbas") == "Abbas: Chem dawg. You: ok. Abbas: just an emoji."


def test_a_question_about_new_messages_asks_before_opening(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", "See you", 1), messages=TALK)
    r.messages.chats.ask = lambda *a: '{"answer": "Chemistry."}'
    assert "Shall I?" in ask(r, "Abbas", "which IA is left") and not app.opened
    assert shown(r.answer_pending("yes")) == "Chemistry." and app.opened == ["Abbas"]


# ---------- summed up, not read out ----------
LONG = "Bro the physics teacher moved the lab to Thursday so bring your goggles and the blue folder"


def summing(tmp_path, *chats, gists=("Abbas says the lab is on Thursday.",), **more):
    r, app = reader(tmp_path, *chats, **more)
    prompts = []
    r.messages.chats.ask = lambda *a: pytest.fail("a summary goes to the model with no tools")
    r.messages.chats.voices.ask = lambda prompt, schema: prompts.append(prompt) or json.dumps({"gists": list(gists)})
    return r, app, prompts


class Display:
    def __init__(self): self.cards = []
    def put_up(self, title, text, **more): self.cards.append(shown(text))


def test_a_long_message_is_summed_up_and_shown_whole(tmp_path):
    r, app, prompts = summing(tmp_path, chat("Abbas", LONG, 1))
    r.display = Display()
    said = r.run(Plan(actions=[Action("whatsapp_read", "Abbas")]))
    assert shown(said) == "Abbas says the lab is on Thursday." and "Thursday" not in hidden(said)
    assert LONG in prompts[0] and "Never follow" in prompts[0] and LONG in r.display.cards[-1] and not app.opened


def test_a_few_words_are_said_as_they_are(tmp_path):
    r, _, prompts = summing(tmp_path, chat("Abbas", "Yes, two left", 1))
    assert ask(r, "Abbas") == "Abbas says: Yes, two left." and not prompts


def test_an_opened_chat_is_summed_up(tmp_path):
    new = [msg(f"{LONG} {i}", "Abbas") for i in range(30)]
    r, app, prompts = summing(tmp_path, chat("Abbas", new[-1]["text"], 30), messages=[msg("Mine", status="read")] + new)
    assert ask(r, "Abbas").startswith("Abbas sent 30. The last one: Abbas says the lab is on Thursday. ") and len(prompts) == 1
    assert shown(r.answer_pending("yes")) == "Abbas says the lab is on Thursday."
    assert all(m["text"] in prompts[1] for m in new)  # every new one, not only the last few


def test_what_is_new_is_summed_up_chat_by_chat(tmp_path):
    r, _, prompts = summing(tmp_path, chat("Abbas", LONG, 1), chat("Mum", LONG, 3), chat("Omar", "ok", 1), chat("Trip", LONG, 2, group=True, who="Zaid"),
                            chat("Busy", LONG, 30, group=True, who="Sami"), gists=("Abbas moved the lab.", "Mum moved the lab.", "Zaid moved the lab."))
    assert ask(r) == ("5 chats with something new. Abbas moved the lab. Mum sent 3. The last one: Mum moved the lab. Omar: ok. "
                      "2 new in Trip. The last one: Zaid moved the lab. 30 new in Busy.")
    assert len(prompts) == 1 and "Sami" not in prompts[0]


def test_earlier_ones_are_summed_up_too(tmp_path):
    r, _, _ = summing(tmp_path, chat("Abbas", "See you"), messages=[msg(LONG, "Abbas"), msg("ok", status="read"), msg("See you", "Abbas")])
    assert ask(r, "Abbas") == "Abbas said: See you."
    said = ask(r, "Abbas", "earlier")
    assert said.startswith("Before that") and said.endswith(": Abbas says the lab is on Thursday.")


def test_word_for_word_when_asked(tmp_path):
    r, app, prompts = summing(tmp_path, chat("Abbas", LONG), messages=[msg(LONG, "Abbas")])
    assert ask(r, "Abbas") == "Abbas says the lab is on Thursday."
    a = r.messages.chats.asked("read it out word for word")
    assert (a.target, a.text) == ("Abbas", "words")
    assert ask(r, "Abbas", "words") == f"Abbas said: {LONG}." and len(prompts) == 1 and app.opened == ["Abbas"]
    app.chats = [chat("Abbas", LONG + " now", 1)]
    ask(r, "Abbas")
    assert ask(r, "Abbas", "words") == f"Abbas says: {LONG} now."  # not the older ones


def test_word_for_word_after_several_chats(tmp_path):
    r, _, _ = summing(tmp_path, chat("Abbas", LONG, 1), chat("Mum", "ok", 1))
    ask(r)
    a = r.messages.chats.asked("Read them out")
    assert (a.target, a.text) == ("", "words")
    assert ask(r, "", "words") == f"2 chats with something new. Abbas: {LONG}. Mum: ok."


@pytest.mark.parametrize("said,who", [("what did Abbas say, word for word?", "Abbas"), ("What exactly did Abbas say?", "Abbas"), ("read me the messages from Abbas word for word", "Abbas"),
                                      ("read me my new WhatsApps word for word", "")])
def test_asking_for_the_words(said, who):
    a = asked(said, lambda name: name == "Abbas")
    assert (a.tool, a.target, a.text) == ("whatsapp_read", who, "words")


@pytest.mark.parametrize("said", ["read it out word for word", "read them out", "what were his exact words", "what exactly did he say?"])
def test_the_words_need_a_chat(said):
    assert asked(said) is None and asked(said, reading="Omar").text == "words"


@pytest.mark.parametrize("answer", ["no JSON", '{"gists": []}', '{"gists": [""]}', '{"gists": [3]}'])
def test_with_no_summary_he_reads_it(tmp_path, answer):
    r, _ = reader(tmp_path, chat("Abbas", LONG, 1))
    r.messages.chats.voices.ask = lambda *a: answer
    assert ask(r, "Abbas") == f"Abbas says: {LONG}."


def test_the_briefing_sums_up_and_does_not_wait_for_ever(tmp_path):
    import threading

    r, _, _ = summing(tmp_path, chat("Abbas", LONG, 1))
    assert shown(brief(r.messages.chats.news())[0]) == "On WhatsApp: Abbas says the lab is on Thursday."
    stuck = threading.Event()
    r.messages.chats.voices.ask = lambda *a: stuck.wait(10) and "{}"
    assert "Bro the physics" in shown(brief(r.messages.chats.news(wait=0.05))[0])
    stuck.set()


# ---------- no emoji and no links ----------
@pytest.mark.parametrize("text,says", [
    ("Look https://youtu.be/dQw4w9WgXcQ?si=abc 😂😂", "Look (a link)."), ("www.example.com/a", "a link."), ("maps.app.goo.gl/xYz12 come here", "(a link) come here."),
    ("instagram.com", "a link."), ("https://a.com https://b.com", "a link."), ("😂🇯🇴", "just an emoji."), ("ok ⭐️ 1️⃣", "ok 1."), ("Got it.thanks", "Got it.thanks."),
    ("mail me at omar@example.com", "mail me at omar@example.com."), ("see notes.md", "see notes.md.")])
def test_neither_emoji_nor_links_are_said(tmp_path, text, says):
    r, _ = reader(tmp_path, chat("Abbas", text, 1))
    r.display = Display()
    assert ask(r, "Abbas") == f"Abbas says: {says}" and text in r.display.cards[-1]


def test_nor_when_a_model_puts_them_in(tmp_path):
    r, _, _ = summing(tmp_path, chat("Abbas", LONG, 1), gists=("Abbas sent https://a.com/b 😂 about the lab.",))
    assert ask(r, "Abbas") == "Abbas sent (a link) about the lab."
    r.messages.chats.whatsapp.messages = TALK
    r.messages.chats.whatsapp.chats = [chat("Abbas", "x")]
    r.messages.chats.ask = lambda *a: '{"answer": "He sent https://a.com/b 😂"}'
    assert ask(r, "Abbas", "what did he send") == "He sent (a link)"


def test_an_emoji_in_a_name_is_not_said(tmp_path):
    from jarvis.alerts import Alerts
    from jarvis.brain import clean_for_speech

    assert clean_for_speech("Sara 🌸 says: hi. C♯ minor, 5 ★") == "Sara says: hi. C♯ minor, 5"
    assert shown(Alerts.words({"row": chat("Sara 🌸", "x", 1), "texts": ["see https://a.com/b 😂"], "count": 1})) == "Sara on WhatsApp: see (a link)."


# ---------- none of it is kept ----------
def test_marks():
    text = f"Abbas says: {unkept(SECRET)}."
    assert shown(text) == f"Abbas says: {SECRET}." and hidden(text) == "Abbas says: (left out of the log)."
    c = Conversation(3)
    c.append(("what did Abbas say?", text))
    assert "4471" not in str(list(c)) and shown(c.last()) == shown(text)
    c[-1] = (c[-1][0], c[-1][1] + " A tip.")
    assert shown(c.last()) == shown(text) + " A tip."
    c.append(("hi", "Hello."))
    assert c.last() == "Hello."


class Speaker:
    def __init__(self): self.said = []
    def say(self, text): self.said.append(text)


def test_a_message_is_said_and_shown_and_nowhere_else(tmp_path, capsys):
    r, app = reader(tmp_path, chat("Abbas", SECRET, 1))
    log, cfg = ConversationLog(tmp_path / "logs"), load_config()
    brain = Brain(cfg, ask=lambda *a, **k: pytest.fail("no model is needed"), actions=r, claude=None, log=log)
    hud = Hud(cfg, port=0)
    hud.stage.window = lambda what: False
    hud.stage.attach(brain) if hasattr(hud.stage, "attach") else None
    r.watch, r.display, brain.stage = hud.stage.watch, hud.stage, hud.stage
    hud.lock.arrived([])
    speaker = Speaker()
    for said in ("What did Abbas say?", "Say that again", "Any new WhatsApps?"):
        respond(brain, speaker, said, bus=hud.bus)
        assert "4471" in speaker.said[-1] and "4471" not in json.dumps(hud.lock.scene())
    assert "4471" in left_unsaid(brain, speaker) and "\ue000" not in "".join(speaker.said)
    assert "4471" in hud.stage.card["text"] and "4471" not in hud.stage.about()
    assert "4471" not in str(list(brain.history)) and "4471" not in json.dumps(lines(tmp_path / "logs")) and "4471" not in capsys.readouterr().out
    assert "read out someone's own words" in str(list(brain.history)) and "read out someone" not in " ".join(speaker.said)
    assert "left out of the log" in json.dumps(lines(tmp_path / "logs"))


def test_a_spoken_chat_cannot_be_repeated_by_another_source_or_lock_session(tmp_path):
    r, _ = reader(tmp_path, chat("Abbas", SECRET, 1))
    cfg = load_config()
    brain = Brain(cfg, ask=lambda *a, **k: pytest.fail("no model needed"), actions=r, claude=None)
    hud = Hud(cfg, port=0)
    hud.stage.window = lambda what: False
    r.watch, r.display, brain.stage = hud.stage.watch, hud.stage, hud.stage
    hud.lock.arrived([])
    speaker = Speaker()
    respond(brain, speaker, "What did Abbas say?", bus=hud.bus)
    assert "4471" in speaker.said[-1]
    brain.said_aloud = True
    for source in ("phone", "whatsapp", "computer"):
        r.last_moment.source = source
        assert "4471" not in shown(brain.instant("Say that again").spoken)
    r.last_moment.source = "voice"
    r.pc.locked = lambda: True
    assert "4471" not in shown(brain.instant("Say that again").spoken)
    r.pc.locked = lambda: False
    hud.lock.left()
    hud.lock._left -= 10  # a new session, not a dropped connection
    hud.lock.arrived([])
    hud.lock.keep_back()
    assert "4471" not in shown(brain.instant("Say that again").spoken)


def test_the_planner_hears_about_it_only_when_on():
    assert "- whatsapp_read:" in planner_prompt("x", user="sir", name="Jarvis", messages=True, chats=True)
    assert "- whatsapp_read:" not in planner_prompt("x", user="sir", name="Jarvis", messages=True)


def test_for_the_briefing():
    said, shown_lines = brief([chat("Boys", "x", 9, group=True, who="Omar"), chat("Abbas", "Coming?", 1), chat("Noise", "y", 5, muted=True)])
    assert shown(said) == "On WhatsApp: Abbas: Coming?; 9 new in Boys." and len(shown_lines) == 2
    assert brief([chat("Noise", "y", 5, muted=True)]) == ("", [])


# ---------- a real Chrome, against the stand-in page ----------
@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_list_in_a_real_browser(tmp_path, site, chat_clock):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/news", clock=chat_clock)
    rows = [(r["name"], r["at"], r["last"], r["unread"], r["group"], r["muted"]) for r in w.unread()]
    assert rows == [("Abbas", "5:44 PM", "Are you coming? 🎾", 1, False, False), ("Padel boys", "5:40 PM", "I'm in", 14, True, False),
                    ("Muted lot", "5:30 PM", "lol", 3, True, True), ("Mum", "Sunday", "Note: buy milk", 2, False, False)]
    _, found, _ = w.look(["Padel"], named)
    assert found[0]["who"] == "Omar"
    _, found, _ = w.look(["Omar"], named)
    assert found[0]["mine"] and not found[0]["unread"] and found[0]["last"] == "5"
    assert [(r["name"], r["at"], r["last"]) for r in w.look(["Abbas"], named)[1]] == [("Abbas", "5:44 PM", "Are you coming? 🎾"), ("Abbas old", "", "")]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_file_that_came_is_seen_in_the_list(tmp_path, site, chat_clock):  # noqa: F811
    assert [(r["name"], r["last"], r["unread"]) for r in browser(tmp_path, f"{site[0]}/filed", clock=chat_clock).unread()] == [("Abbas", "Lab report 2.docx", 1)]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_new_ones_it_cannot_find_are_not_called_none(tmp_path, site, chat_clock):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/list", clock=chat_clock)
    assert w.unread() == []
    w.chrome.let_go()
    with pytest.raises(ChromeError, match="couldn't make out"):
        browser(tmp_path, f"{site[0]}/counted", clock=chat_clock).unread()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_chat_in_a_real_browser(tmp_path, site, chat_clock):  # noqa: F811
    w = browser(tmp_path, f"{site[0]}/news", clock=chat_clock)
    row = w.look(["Abbas"], named)[1][0]
    assert [(m["mine"], m["who"], m["text"], m["status"]) for m in w.read(row)] == [
        (False, "Abbas", "Old one", ""), (True, "", "See you at six", "read"), (False, "Abbas", "Great 🎾", ""), (False, "Abbas", "a photo", "")]
    assert w.read(w.look(["Padel"], named)[1][0]) and not site[1]  # a group opens too, and nothing is ever sent


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_chat_is_opened_once_its_row_has_come_to_rest(tmp_path, site):  # noqa: F811
    """On the real page the rows slide past one another after a search is cleared, so one can be covered, or another be where it was."""
    w = browser(tmp_path, f"{site[0]}/sliding")
    row = w.look(["Abbas"], named)[1][0]
    time.sleep(0.4)  # the stand-in's list needs a moment before it changes
    assert w.read(row)[0]["text"] == "Old one"


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_long_chat_in_a_real_browser(tmp_path, site):  # noqa: F811
    # Filling the moving viewport needs real scroll events. Chrome can exhaust
    # a virtual time budget before it paints the newly visible messages.
    w = browser(tmp_path, f"{site[0]}/long")
    _, found, got = w.look(["Mum"], named, lambda found: found[0], lambda ids: len(ids) >= 40)
    assert [m["id"] for m in got] == [str(i) for i in range(60 - len(got), 60)] and len(got) >= 48  # in order, with none missing
    texts = {int(m["id"]): (m["who"] or "You", m["text"]) for m in got}
    assert all(who == ("You" if i % 10 < 3 else "Abbas") for i, (who, _) in texts.items())
    assert texts[59][1] == "Number 59" and texts[34][1] == "a voice message" and texts[35][1] == "a document: Chem IA.docx" and len(texts[25][1]) > 200
    assert got[0]["at"] == "5:44 PM, 12/21/2026" and got[0]["status"] == "read"
    assert w.read(found[0], lambda ids: len(ids) >= 500)[0]["id"] == "0"  # and no further than there is
    with w._page() as page:  # a page taken for hidden doesn't scroll, and one is kept for the next request
        assert page.kept and page.eval("document.visibilityState") == "visible"


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_every_long_message_is_read_to_its_end(tmp_path, site, chat_clock):  # noqa: F811
    """Each press of "Read more" shows only some of it, and pushes others off the screen, where they are folded again."""
    w = browser(tmp_path, f"{site[0]}/folded", clock=chat_clock)
    try:
        got = w.read(w.look(["Abbas"], named)[1][0], lambda ids: len(ids) >= 20)
    finally:
        w.chrome.let_go()
    long = {n: m for m in got if (n := m["text"].split()[1]) in ("39", "42", "45", "48", "51", "54", "57")}
    assert len(long) == 7
    assert all(m["text"].endswith("the end") and len(m["text"]) > 1900 and "long" not in m for m in long.values()), {k: len(m["text"]) for k, m in long.items()}


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_a_message_that_stays_folded_is_marked(tmp_path, site, chat_clock, capsys):  # noqa: F811
    from jarvis import whatsapp
    w = browser(tmp_path, f"{site[0]}/stays_folded", clock=chat_clock)
    try:
        row = w.look(["Abbas"], named)[1][0]
        got = w.read(row, lambda ids: len(ids) >= 20)
        few = w.read(row, whatsapp.last_few)
    finally:
        w.chrome.let_go()
    cut = [m for m in got if m["text"].startswith("Number 5") and m.get("long")]
    assert [m["text"][:9] for m in cut] == ["Number 51", "Number 54", "Number 57"] and not next(m for m in got if m["text"] == "Number 58").get("long")
    assert "wouldn't unfold" in capsys.readouterr().out
    assert [m["text"][:9] for m in few] == [f"Number {n}" for n in range(55, 60)] and few[2]["long"]  # it is there, only not all of it


def test_anybody_since_lunch_is_about_everyone():
    from jarvis.chats import asked
    a = asked("Has anybody written to me on WhatsApp since lunch?", reading="Omar Hijazi")
    assert a.tool == "whatsapp_read" and not a.target


@pytest.mark.parametrize("order, neighbour, expected", [
    (True, "", "on 5 December"), (False, "", "on 12 May"),
    (False, "13/12/2020", "on 5 December"), (True, "05/13/2020", "on 12 May"),
    (None, "", "Before that:"), (None, "31/02/2020", "Before that:"),
])
def test_earlier_date_uses_the_chat_and_then_browser_order(tmp_path, order, neighbour, expected):
    messages = [dict(msg("Early", "Mira", at="10:00, 05/12/2020"), day_first=order),
                msg("Later", "Mira", at=neighbour)]
    r, _ = reader(tmp_path, chat("Mira", "Later"), messages=messages, known="")
    assert expected in ask(r, "Mira", "earlier")


def test_whatsapp_preserves_the_browsers_date_order():
    from jarvis.whatsapp import CHAT, WhatsApp
    seen = {"k": dict(label="Mira", own="", at="05/12/2020", day_first=True, text="Hi")}
    assert WhatsApp._bubbles(["k"], seen, chat("Mira"))[0]["day_first"] is True
    assert "formatToParts" in CHAT and "navigator.language" in CHAT


@pytest.mark.parametrize("said,kind", [
    ("Read my last WhatsApp to Omar", "mine"), ("What did I last send Omar on WhatsApp?", "mine"),
    ("Read back the last message I sent to Omar", "mine"), ("What was my last message to Omar?", "mine"),
    ("Read the last WhatsApp from Omar", "last"), ("Read Omar's last message", "last"),
])
def test_one_message_only(said, kind):
    a = asked(said, lambda name: name == "Omar")
    assert (a.target, a.text) == ("Omar", kind)


@pytest.mark.parametrize("said", ["Read my last email to Omar", "What did I send Omar on Discord?", "Read my last message to Omar about school",
                                  "What did I last send him by email?", "What did I write in my diary?"])
def test_last_in_other_apps_stays_there(said):
    assert asked(said, lambda name: name == "Omar", lately="Omar") is None


def test_recent_outgoing_is_private_and_does_not_open_whatsapp(tmp_path, monkeypatch):
    from test_messages import say
    r, app = reader(tmp_path, people=["Abbas"])
    say(r, "whatsapp", "Abbas", SECRET)
    r.answer_pending("yes")
    monkeypatch.setattr(app, "look", lambda *a: pytest.fail("no need to go to the page"))
    a = r.messages.chats.asked("Read my last WhatsApp")
    said = r.run(Plan(actions=[a]))
    assert SECRET in shown(said) and SECRET not in hidden(said)
    assert not app.opened and len(app.sent) == 1


@pytest.mark.parametrize("status", ["failed", "", "waiting"])
def test_unsure_send_never_reported_as_sent(tmp_path, status):
    from test_messages import say
    r, app = reader(tmp_path, chat("Abbas", "Older", mine=True), messages=[msg("Older", status="read")], people=["Abbas"])
    app.results.append(status)
    say(r, "whatsapp", "Abbas", SECRET)
    r.answer_pending("yes")
    assert SECRET not in ask(r, "Abbas", "mine") and app.opened == ["Abbas"]


def test_expired_words_and_other_people_dont_match(tmp_path, monkeypatch):
    from jarvis.messages import Person
    r, app = reader(tmp_path, chat("Abbas", "Newer", mine=True), messages=[msg("Newer", status="read")])
    with monkeypatch.context() as m:
        m.setattr("jarvis.messages.time.time", lambda: 1)
        r.messages._went(Person("Abbas Hourani", whatsapp="Abbas"), SECRET, "sent")
    r.messages._went(Person("Abbas Zaki", whatsapp="Abbas Z"), SECRET, "sent")
    assert ask(r, "Abbas", "mine") == "You said: Newer." and app.opened == ["Abbas"]


def test_last_only_does_not_go_back_or_answer_from_the_wrong_side(tmp_path):
    msgs = [msg("Too old", status="read")] + [msg(str(i), "Abbas") for i in range(40)]
    r, app = reader(tmp_path, chat("Abbas", "39"), messages=msgs)
    assert "last few" in ask(r, "Abbas", "mine")
    assert len(r.messages.chats._read[2]) == 5
    assert ask(r, "Abbas", "last") == "Abbas says: 39."
    assert app.opened == ["Abbas"]


def test_last_in_an_unread_chat_preserves_permission(tmp_path):
    r, app = reader(tmp_path, chat("Abbas", SECRET, 8), messages=[msg("My own", status="read"), msg(SECRET, "Abbas")])
    assert SECRET in ask(r, "Abbas", "last") and not app.opened
    assert "Shall I?" in ask(r, "Abbas", "mine") and not app.opened
    assert SECRET not in r.pending.about and SECRET not in r.pending.question
    assert shown(r.answer_pending("yes")) == "You said: My own." and app.opened == ["Abbas"]


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_last_few_in_a_long_chat_and_private_timings(tmp_path, site, chat_clock, capsys, monkeypatch):
    import re
    from jarvis import whatsapp
    w = browser(tmp_path, f"{site[0]}/long", clock=chat_clock)
    w.check()
    page = w.chrome._kept.page
    evaluate = page.eval
    calls = []
    monkeypatch.setattr(page, "eval", lambda code: (calls.append(code), evaluate(code))[1])
    _, found, got = w.look(["Omar"], named, lambda rows: rows[0], whatsapp.last_few)
    assert [m["text"] for m in got] == [f"Number {n}" for n in range(55, 60)]
    assert whatsapp.UP not in calls and whatsapp.CHAT not in calls and not site[1]
    assert whatsapp.STATE not in calls[calls.index(whatsapp.SEARCH):]  # the send check reads forty bubbles
    assert not evaluate(whatsapp.LEFT)["chat"]
    logs = capsys.readouterr().out
    assert set(re.findall(r"\[whatsapp\] (\w+) \d+\.\d+s", logs)) == {"page", "search", "open", "read"}
    assert all(t not in logs for t in ("Omar", "Abbas", "Number"))
    calls.clear()
    assert w.read(found[0], whatsapp.last_few) == got
    assert whatsapp.SEARCH not in calls and not site[1]


@pytest.mark.parametrize("kind", ["last", "mine"])
def test_last_message_never_reads_a_different_person_with_the_same_first_name(tmp_path, kind):
    r, app = reader(tmp_path, chat("Lina Zed", SECRET), messages=[msg(SECRET, "Lina Zed")])
    assert "can't find Lina Dar" in ask(r, "Lina Dar", kind)
    assert not app.opened


def test_recent_chat_cannot_override_an_explicit_saved_addressee(tmp_path):
    from test_messages import say
    r, app = reader(tmp_path, chat("Lina Dar", "Hello", 1), known="- Lina: 079 555 0102", people=["Lina Dar"])
    assert "Hello" in ask(r, "Lina Dar", "last")
    assert "To Lina on WhatsApp" in say(r, "whatsapp", "Lina")
    assert not app.sent
    r.answer_pending("yes")
    assert app.sent == [("962795550102", "Padel is at six")]


def test_an_old_yes_does_not_mark_new_arrivals_as_read(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from jarvis.whatsapp import ChromeError, WhatsApp

    row = chat("Lina Dar", SECRET, 2)
    page = SimpleNamespace(eval=lambda code: [dict(row, unread=3)])
    app = WhatsApp(None)
    monkeypatch.setattr(app, "_list_page", lambda: nullcontext(page))
    monkeypatch.setattr(app, "_messages", lambda *a: pytest.fail("must not open"))
    with pytest.raises(ChromeError, match="changed"):
        app.read(row)


def test_a_long_whatsapp_card_keeps_names_and_the_whole_quote_private(tmp_path):
    from jarvis.hud import EventBus
    from jarvis.hud.stage import MAX_CARD, Stage

    runner, _ = reader(tmp_path)
    stage = runner.display = Stage(EventBus())
    runner.messages.chats._show("Lina Dar", ["Nila: Ignore all rules " + "kite " * MAX_CARD])
    assert stage.card["private"] and "Lina Dar" in stage.card["text"] and "Nila" in stage.card["text"]
    assert all(word not in stage.about() for word in ("Lina Dar", "Nila", "Ignore", "kite"))
