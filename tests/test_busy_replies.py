"""Answering for the user while they are busy (busy_replies.py): only people they picked, only the words they heard, and never twice."""
import json
from datetime import datetime, timedelta

import pytest
from test_messages import CHROME, FakeWhatsApp, browser, chat, make, site  # noqa: F401

from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, Plan, planner_prompt
from jarvis.alerts import Alerts
from jarvis.busy_replies import MARK, BusyReplies, asked, automatic
from jarvis.chats import Chats
from jarvis.conversation import shown
from jarvis.own_chrome import ChromeError
from jarvis.whatsapp import NotThere

NOW = datetime(2026, 12, 22, 17, 30)
KNOWN = lambda name: name.lower() in ("omar", "abbas")  # noqa: E731
GAME = "This is Jarvis, Mohammed's assistant (automatic reply). Mohammed is in a game right now. I'll pass on that you wrote."


# ---------- understanding ----------
@pytest.mark.parametrize("said,who,when", [
    ("Answer Omar for me when I'm gaming", "Omar", "I'm gaming"), ("Jarvis, when I'm gaming, answer Omar", "Omar", "I'm gaming"), ("reply to Omar and Abbas for me while I'm busy", "Omar and Abbas", "I'm busy"),
    ("tell Omar I'm in a game if he messages me", "Omar", "I'm in a game"), ("answer my mum on WhatsApp when I'm studying", "mum", "I'm studying"), ("turn on busy replies for Omar", "Omar", ""),
    ("turn on busy replies", "", ""), ("answer everyone when I'm gaming", "everyone", "I'm gaming"), ("answer Sara for me when I'm in a game or studying", "Sara", "I'm in a game or studying")])
def test_what_sets_it_up(said, who, when):
    a = asked(said, KNOWN)
    assert a and (a.tool, a.target, a.to, a.text.lower()) == ("busy_replies", "on", who, when.lower())


@pytest.mark.parametrize("said", [
    "answer the question when I'm studying", "answer me when I'm gaming", "answer Omar", "tell Omar I'm in a game", "answer Omar on Discord when I'm gaming", "answer my emails when I'm busy", "when I'm gaming, mute Discord",
    "tell me if Omar messages me", "answer the phone when I'm busy", "reply to him when I'm busy", "message Omar that I'm busy", "when Omar replies, open my notes", "text Omar when I'm done gaming"])
def test_other_requests_are_left_alone(said):
    assert asked(said, KNOWN) is None


# ---------- stand-ins ----------
class Setup:
    def __init__(self, tmp_path, *results, on=("Omar",), user="Mohammed", **more):
        self.app = FakeWhatsApp(*results, people=["Omar", "Sara", "Abbas"], **more)
        self.app.chats = [chat(n, "hi") for n in self.app.people]
        self.r = make(tmp_path, whatsapp=self.app)
        self.r.messages.chats = self.chats = Chats(self.r.messages)
        self.time, self.now, self.path = 1000.0, NOW, tmp_path / "busy.json"
        self.alerts = self.chats.alerts = Alerts(self.chats, clock=lambda: self.time)
        self.gaming, self.studying, self.quiet, self.mine = False, False, False, True
        self.user = user
        self.start()
        if on:
            self.ask(" and ".join(on))
            self.say("yes")

    def start(self):
        self.b = self.r.busy = self.chats.busy = BusyReplies(self.r, self.path, self.user, now=lambda: self.now, clock=lambda: self.time)
        self.b.game, self.b.study, self.b.here = lambda: self.gaming, lambda: self.studying, lambda: self.mine
        self.alerts.also = [self.b]

    def ask(self, to="Omar", text="when I'm gaming", target="on"):
        return shown(self.r.run(Plan(say="", actions=[Action("busy_replies", target, text=text, to=to)])))

    def say(self, text):
        return self.r.answer_pending(text)

    def wait(self, **later):
        later = timedelta(**(later or {"seconds": 70}))
        self.now += later
        self.time += later.total_seconds()
        return self.b.due(lambda: self.quiet)

    def writes(self, name="Omar", last="yo you on?", unread=1, wait=True, **more):
        row = chat(name, last, unread, at=self.now.strftime("%I:%M %p").lstrip("0"), **more)
        self.app.chats = [row, *[r for r in self.app.chats if r["name"] != name]]
        self.b.saw(self.app.chats)
        return self.wait() if wait else None

    def play(self, on=True):
        self.gaming = on
        return self.b.due(lambda: self.quiet)


# ---------- the yes ----------
def test_every_word_is_read_back_and_nobody_is_on_before_the_yes(tmp_path):
    s = Setup(tmp_path, on=())
    said = s.ask()
    assert GAME in said and "marks what they wrote as read" in said and said.endswith("Shall I do that?") and not s.b.people and not s.path.exists()
    s.play()
    s.writes()
    assert not s.app.sent
    assert s.say("yes").startswith("Done. I'll answer Omar") and [p["name"] for p in s.b.people] == ["Omar"]


def test_no_leaves_it_off(tmp_path):
    s = Setup(tmp_path, on=())
    s.ask()
    s.say("no")
    s.play()
    s.writes()
    assert not s.b.people and not s.app.sent


def test_a_yes_from_elsewhere_or_a_standing_yes_does_not_count(tmp_path):
    s = Setup(tmp_path, on=())
    s.ask()
    s.mine = False
    assert "at this computer" in s.say("yes") and not s.b.people
    assert not s.r.pending.allow
    s.mine = False
    with pytest.raises(ActionError, match="at this computer"):
        s.b.act(Action("busy_replies", "on", text="", to="Omar"))


@pytest.mark.parametrize("to", ["", "everyone", "my friends"])
def test_never_everyone(tmp_path, to):
    with pytest.raises(ActionError, match="people you name"):
        Setup(tmp_path, on=()).b.act(Action("busy_replies", "on", text="when I'm gaming", to=to))


def test_a_group_or_someone_he_cannot_find_is_not_added(tmp_path):
    s = Setup(tmp_path, on=())
    s.app.chats = [chat("Padel boys", "hi", group=True)]
    for who, why in (("Padel boys", "is a group"), ("Zaid", "can't find")):
        with pytest.raises(ActionError, match=why):
            s.b.act(Action("busy_replies", "on", text="", to=who))


def test_two_of_a_name_are_asked_about(tmp_path):
    s = Setup(tmp_path, on=())
    s.app.chats = [chat("Omar Daoud"), chat("Omar Khalil")]
    assert "Which Omar" in s.ask()
    assert "answer Omar Khalil on WhatsApp" in shown(s.say("Khalil"))
    s.say("yes")
    assert [p["name"] for p in s.b.people] == ["Omar Khalil"]


def test_the_name_friends_know_is_asked_when_he_only_says_sir(tmp_path):
    s = Setup(tmp_path, on=(), user="sir")
    assert "What name" in s.ask()
    assert GAME in shown(s.say("Mohammed"))
    s.say("yes")
    s.start()
    assert s.b.name == "Mohammed" and s.b.people


def test_just_say_im_busy(tmp_path):
    s = Setup(tmp_path, on=())
    s.ask()
    said = shown(s.say("just say I'm busy"))
    assert "Mohammed is busy right now" in said and "a game right now" not in said and not s.b.people
    s.say("yes")
    s.play()
    s.writes()
    assert "is busy right now" in s.app.sent[0][1] and "game" not in s.app.sent[0][1]


# ---------- answering ----------
def test_someone_picked_gets_one_answer_and_the_user_hears_of_it_after(tmp_path):
    s = Setup(tmp_path)
    s.play()
    s.writes(wait=False)
    assert s.b.holds(s.app.chats[0]) and s.wait(seconds=30) is None and not s.app.sent  # they may be reading it on the phone
    s.wait(seconds=40)
    assert s.app.sent == [("Omar", GAME)]
    for later in ("hello?", "answer me", "bro"):
        s.writes(last=later)
    s.writes("Sara")
    assert len(s.app.sent) == 1
    s.quiet = True
    assert s.play(False) is None
    s.quiet = False
    said = s.b.due()
    assert "Omar wrote on WhatsApp" in said and "yo you on" in said and "I answered Omar" in said and s.b.due() is None


def test_nobody_is_answered_when_the_user_is_free_or_busy_with_something_else(tmp_path):
    s = Setup(tmp_path)
    s.writes()
    s.studying = True
    s.writes()
    assert not s.app.sent and not s.b.waiting()


def test_what_was_written_before_the_game_or_long_ago_is_not_answered(tmp_path):
    s = Setup(tmp_path)
    s.writes(wait=False)
    s.now += timedelta(minutes=5)
    s.play()
    s.b.saw(s.app.chats)
    s.wait()
    s.writes(wait=False)
    s.wait(minutes=30)
    s.app.chats = [{**s.app.chats[0], "at": "Yesterday"}]
    s.b.saw(s.app.chats)
    s.wait()
    assert not s.app.sent


@pytest.mark.parametrize("more", [{"last": f"This is Friday, Omar's assistant {MARK}. Omar is busy right now."}, {"last": "this is x (AUTOMATIC  reply) hi"}, {"mine": True}, {"unread": 0}, {"last": "Reacted 👍 to: hi"}])
def test_nothing_to_answer(tmp_path, more):
    s = Setup(tmp_path)
    s.play()
    s.writes(**more)
    assert not s.app.sent


def test_two_of_them_never_go_back_and_forth(tmp_path):
    s = Setup(tmp_path)
    s.play()
    s.writes()
    assert automatic(s.app.sent[0][1])
    for _ in range(5):
        s.writes(last=s.app.sent[0][1])
    assert len(s.app.sent) == 1


def test_never_twice_within_three_hours_nor_more_than_twice_a_day(tmp_path):
    s, sent = Setup(tmp_path), []
    for hours in (0, 1, 2.5, 4, 4):
        s.play(False)
        s.now += timedelta(hours=hours) if s.now.hour + hours < 24 else timedelta(hours=hours)
        s.play()
        s.writes()
        sent.append(len(s.app.sent))
    assert sent == [1, 1, 2, 2, 2]


@pytest.mark.parametrize("change", ["read", "more", "stopped", "free", "back"])
def test_it_looks_once_more_before_it_goes(tmp_path, change):
    s = Setup(tmp_path)
    s.play()
    s.writes(wait=False)
    look = s.app.send_to

    def send_to(name, text, still):
        if change == "read":
            s.app.chats[0]["unread"] = 0
        elif change == "stopped":
            s.b.handle("stop answering Omar for me")
        elif change == "free":
            s.gaming = False
        elif change == "back":
            s.b.handle("I'll be back around 8 PM")
        else:
            s.app.chats[0]["last"] = f"x {MARK}"
        return look(name, text, still)
    s.app.send_to = send_to
    s.wait()
    assert not s.app.sent and not s.b.untold and not s.b.sent.get("Omar@lid")


def test_it_is_written_down_before_it_goes(tmp_path):
    s = Setup(tmp_path)
    s.play()
    look = s.app.send_to

    def send_to(name, text, still):
        kept = json.loads(s.path.read_text())
        assert kept["sent"]["Omar@lid"] and kept["untold"][0]["how"] == "maybe"
        look(name, text, still)
        raise SystemExit
    s.app.send_to = send_to
    with pytest.raises(SystemExit):
        s.writes()
    s.app.send_to = look
    s.start()  # cut off, and started again in the same game
    s.play()
    s.writes(last="hello??")
    assert len(s.app.sent) == 1 and "can't tell whether" in s.play(False)


def test_what_cannot_be_written_down_does_not_go(tmp_path, monkeypatch):
    s = Setup(tmp_path)
    s.play()
    monkeypatch.setattr(BusyReplies, "_save", lambda self: (_ for _ in ()).throw(OSError("full")))
    s.writes()
    s.wait()
    assert not s.app.sent


def test_one_that_may_have_gone_is_never_sent_again(tmp_path):
    s = Setup(tmp_path, "", RuntimeError("x"))
    s.play()
    s.writes()
    s.writes(last="??")
    assert len(s.app.sent) == 1 and "can't tell whether" in s.play(False)


def test_whatsapp_failing_is_tried_once_more_and_then_told(tmp_path):
    s = Setup(tmp_path)
    s.play()
    tries = []
    s.app.send_to = lambda *a: tries.append(a) or (_ for _ in ()).throw(ChromeError("no page, so nothing was sent."))
    s.writes()
    for _ in range(4):
        s.wait()
        s.b.saw(s.app.chats)
    assert len(tries) == 2 and "I couldn't answer Omar" in s.play(False)


def test_failing_once_the_chat_was_opened_is_told_and_not_tried_again(tmp_path):
    s = Setup(tmp_path, ChromeError("There's a half-written message, so I've sent nothing."))
    s.play()
    s.writes()
    s.writes(last="hello?")
    assert not s.app.sent and "I couldn't answer Omar" in s.play(False)


def test_a_file_he_cannot_read_answers_nobody(tmp_path):
    s = Setup(tmp_path)
    s.path.write_text('{"people": [{"name": "Omar"')
    s.start()
    assert not s.b.people


def test_whom_he_waits_for_anyway_is_left_to_that(tmp_path):
    s = Setup(tmp_path)
    other = type("O", (), {"expects": lambda self, row: row["name"] == "Omar", "saw": lambda *a: None, "holds": lambda *a: False, "due": lambda *a: None})()
    s.alerts.also.append(other)
    s.play()
    s.writes()
    assert not s.app.sent


# ---------- what a review found ----------
@pytest.mark.parametrize("said", ["I'm fine with that", "I'm good", "I'm not sure", "use it", "I am down"])
def test_a_name_is_only_changed_by_naming_one_and_with_the_yes(tmp_path, said):
    s = Setup(tmp_path)
    s.ask("Sara")
    s.say(said)
    s.ask("Sara")
    assert "This is Jarvis, Mo's assistant" in shown(s.say("call me Mo"))
    s.say("no")
    s.play()
    s.writes()
    assert s.app.sent == [("Omar", GAME)] and not s.b.name
    s.ask("Sara")
    s.say("call me Mo")
    s.say("yes")
    assert s.b.called() == "Mo"


def test_the_name_cannot_be_changed_from_elsewhere(tmp_path):
    s = Setup(tmp_path)
    s.ask("Sara")
    s.mine = False
    s.say("call me Loser")
    assert s.b.called() == "Mohammed" and [p["name"] for p in s.b.people] == ["Omar"]


def test_typing_is_no_message(tmp_path):
    s = Setup(tmp_path)
    s.play()
    s.writes(last=f"I'm busy {MARK}")
    s.writes(last="typing…")
    assert not s.app.sent
    for last in ("you coming?", "typing…", "you coming?", "Omar is typing...", "you coming?", "bring the ball"):
        s.writes(last=last, wait=False)
    s.wait(seconds=30)
    s.writes(last="typing…", wait=False)
    s.wait(seconds=50)
    assert not s.app.sent  # more is coming
    s.wait(seconds=20)
    assert not s.app.sent  # and the last look still sees it
    s.writes(last="bring the ball")
    said = s.play(False)
    assert len(s.app.sent) == 1 and "typing" not in said and "you coming" in said and "bring the ball" in said


def test_a_report_nobody_heard_is_kept(tmp_path):
    s = Setup(tmp_path)
    s.play()
    s.writes()
    assert "Omar wrote" in s.play(False) and s.b.due() is None
    s.start()  # closed before it was said
    assert "Omar wrote" in s.b.due()
    s.b.told()
    s.start()
    assert s.b.due() is None


def test_a_report_leaves_out_the_one_being_sent(tmp_path):
    s = Setup(tmp_path)
    s.play()
    look, said = s.app.send_to, []

    def send_to(*a):
        got = look(*a)
        said.append(s.b.report())
        return got
    s.app.send_to = send_to
    s.writes()
    assert said == [""] and "I answered Omar" in s.b.report()


@pytest.mark.parametrize("said", ["don't answer Omar", "don't reply to Omar"])
def test_not_answering_one_message_keeps_them_on(tmp_path, said):
    s = Setup(tmp_path)
    assert s.b.handle(said) is None and s.b.people


# ---------- by voice ----------
def test_when_they_will_be_back_is_only_ever_what_they_said(tmp_path):
    s = Setup(tmp_path)
    s.play()
    said = s.b.handle("I'll be back around 8 PM")
    assert "in a game right now and should be back around 8 PM." in said
    s.writes()
    assert "should be back around 8 PM" in s.app.sent[0][1]
    s.play(False)
    s.play()
    assert s.b.back is None  # that was for the other game


def test_im_busy_until(tmp_path):
    s = Setup(tmp_path)
    assert "Mohammed is busy right now and should be back around 7 PM" in s.b.handle("I'm busy until 7 PM")
    s.writes()
    assert "around 7 PM" in s.app.sent[0][1]
    assert "Omar" in s.b.handle("I'm free") and s.b.busy is None
    s.b.handle("I'm busy")
    s.now += timedelta(hours=4)
    assert not s.b.waiting()


@pytest.mark.parametrize("said", ["I'm busy", "I'm busy until 8", "I'm free", "who did you answer?", "just say I'm busy", "I'll be back at 8", "stop answering"])
def test_nothing_of_his_when_nobody_is_picked(tmp_path, said):
    assert Setup(tmp_path, on=()).b.handle(said) is None


@pytest.mark.parametrize("said", ["what time is it", "I'm gaming", "I'll be back", "stop", "don't answer the question", "I'm busy with my IA, open it", "don't answer that"])
def test_other_things_said_are_left_alone(tmp_path, said):
    assert Setup(tmp_path).b.handle(said) is None


@pytest.mark.parametrize("said", ["stop answering Omar for me", "stop answering Omar", "turn off busy replies", "don't answer Omar any more", "stop answering people for me when I'm gaming"])
def test_stopping_works_from_anywhere(tmp_path, said):
    s = Setup(tmp_path)
    s.mine = False
    assert "any more" in s.b.handle(said) and not s.b.people
    s.start()
    assert not s.b.people


def test_whom_and_what(tmp_path):
    s = Setup(tmp_path, on=("Omar", "Sara"))
    assert "Omar and Sara" in s.b.handle("who do you answer for me?") and GAME in s.b.handle("who do you answer for me when I'm gaming?")
    assert "Sara" in s.b.handle("stop answering Omar for me") or [p["name"] for p in s.b.people] == ["Sara"]


def test_any_new_whatsapps_has_those_he_answered(tmp_path):
    s = Setup(tmp_path)
    s.play()
    s.writes()
    s.app.chats[0]["unread"] = 0
    said = shown(s.chats._new()[1])
    assert "Omar wrote" in said and "Nothing else new" in said and not s.b.untold


def test_whatsapp_stays_open_in_a_game_only_for_someone_picked_for_games(tmp_path):
    s = Setup(tmp_path)
    s.alerts.playing = lambda: True
    s.gaming = True
    assert not s.alerts._shut()
    s.b.handle("stop answering Omar for me")
    assert s.alerts._shut()


def test_the_planner_only_hears_of_it_when_it_is_there():
    assert "- busy_replies:" in planner_prompt("x", user="sir", name="Jarvis", busy=True) and "- busy_replies:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_all_of_it_through_jarvis(tmp_path, monkeypatch):
    """By what is said alone, with everything else switched on too."""
    import together

    brain, done = together.everything(tmp_path, monkeypatch)
    busy, sent = brain.actions.busy, lambda: [c for c in done.calls if c[0] == "whatsapp"]

    def hear(text):
        return shown((brain.instant(text) or brain.answer(text, brain.local_route(text))).text)
    assert "What name" in hear("when I'm gaming, answer Abbas") and not brain.reactions.rules
    assert "This is Jarvis, Mohammed's assistant (automatic reply)" in hear("Mohammed") and not busy.people
    brain.away_speaker = "phone"
    assert "at this computer" in hear("yes") and not busy.people
    brain.away_speaker = None
    assert hear("yes").startswith("Done.") and [p["name"] for p in busy.people] == ["Abbas Hourani"]
    assert "Abbas Hourani" in hear("who do you answer for me?")
    assert "If Abbas Hourani writes" in hear("I'm busy for two hours")
    assert "stopped answering" in hear("I'm free now")
    assert "Abbas Hourani" in hear("stop answering Abbas for me") and not busy.people and not sent()


# ---------- a real Chrome, against the stand-in page ----------
@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_last_look_in_a_real_browser(tmp_path, site):  # noqa: F811
    w, seen = browser(tmp_path, f"{site[0]}/news"), []
    with pytest.raises(NotThere, match="nothing was sent"):
        w.send_to("Abbas", GAME, lambda row: seen.append(row))
    assert [(r["name"], r["at"], r["last"], r["unread"], r["mine"]) for r in seen] == [("Abbas", "5:44 PM", "Are you coming? 🎾", 1, False)] and not site[1]
    assert w.send_to("Abbas", GAME, lambda row: True) == "delivered" and [n for n, _ in site[1]] == ["Abbas"]
