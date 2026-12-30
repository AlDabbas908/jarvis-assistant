"""Finding a time that suits several people (gather.py): what is understood, which times are offered, and that nobody is asked or told without a yes."""
import json
import re
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from test_messages import FakeWhatsApp, chat, make

from jarvis.actions.pc import ActionError
from jarvis.actions.runner import TOOLS, Action, Plan, planner_prompt
from jarvis.alerts import Alerts
from jarvis.chats import Chats
from jarvis.conversation import hidden, shown
from jarvis.gather import Gather, When, asked, choose, read_days
from jarvis.own_chrome import ChromeError

NOW = datetime(2026, 12, 22, 15, 0)  # a Tuesday


# ---------- understanding ----------
@pytest.mark.parametrize("said,what,to,when,minutes", [
    ("Find a time for padel with Omar and Sara this week", "padel", "Omar, Sara", "this week", 0),
    ("Hey Jarvis, can you find a time for padel with Omar, Sara and Zaid?", "padel", "Omar, Sara, Zaid", "", 0),
    ("find a time to play padel with Omar Khalil on Friday or Saturday evening", "padel", "Omar Khalil", "on Friday or Saturday evening", 0),
    ("find a good time for Omar and Sara to study tomorrow", "to study", "Omar, Sara", "tomorrow", 0),
    ("Find a time this weekend for dinner with Omar", "dinner", "Omar", "this weekend", 0),
    ("When can Omar, Sara and I play padel this week?", "padel", "Omar, Sara", "this week", 0),
    ("when can Omar and I study together?", "to study", "Omar", "", 0),
    ("find a time when Omar and Sara can play padel", "padel", "Omar, Sara", "", 0),
    ("get Omar and Sara together for lunch next week", "lunch", "Omar, Sara", "next week", 0),
    ("arrange padel with Omar and Sara for two hours on Friday at six", "padel", "Omar, Sara", "on Friday at 6", 120),
    ("find a time for padel with my friends this week", "padel", "", "this week", 0),
])
def test_what_starts_it(said, what, to, when, minutes):
    a = asked(said, now=NOW)
    assert a and (a.tool, a.target, a.text, a.to, a.subject, a.count) == ("find_time", "start", what, to, when, minutes)


@pytest.mark.parametrize("said", [
    "when am I free tomorrow?", "find a time to study", "when can Omar play padel?", "find me a playlist with Drake and Travis", "message Omar on WhatsApp that padel is at six", "find a time for padel with him",
    "arrange my windows with Chrome and Word", "when is padel?", "add padel with Omar to my calendar on Friday at 6", "find the time in London", "any news on padel?", "stop finding a time for padel"])
def test_other_requests_are_left_alone(said):
    assert asked(said, now=NOW) is None


@pytest.mark.parametrize("said,kind,what", [
    ("any news on padel?", "news", "padel"), ("has everyone answered about padel?", "news", "padel"), ("has Omar replied about padel yet?", "news", "padel"), ("what time works for everyone?", "news", ""),
    ("when can everyone play padel?", "news", "padel"), ("have you found a time for padel yet?", "news", "padel"), ("who can come to padel?", "news", "padel"),
    ("stop finding a time for padel", "stop", "padel"), ("forget about finding a time", "stop", "")])
def test_asking_about_one_that_is_going(said, kind, what):
    a = asked(said, ["padel"], now=NOW)
    assert a and (a.target, a.text) == (kind, what)


@pytest.mark.parametrize("said", ["any news on physics?", "cancel padel", "stop the music", "did Omar reply?", "forget it"])
def test_what_is_not_about_it(said):
    assert asked(said, ["padel"], now=NOW) is None


@pytest.mark.parametrize("said,days,part,at", [
    ("this week", "22 23 24 25 26", "", None), ("next week", "27 28 29 30 31 1 2", "", None), ("this weekend", "25 26", "", None), ("next weekend", "1 2", "", None), ("", "22 23 24 25 26 27 28 29", "", None),
    ("on Friday or Saturday evening", "25 26", "evening", None), ("tomorrow at 6", "23", "", (18, 0)), ("tonight", "22", "evening", None), ("Sunday to Tuesday", "27 28 29", "", None),
    ("in the next three days", "22 23 24 25", "", None), ("2026-12-25", "25", "", None), ("between Thursday and Saturday", "24 25 26", "", None), ("Friday at 18:00", "25", "", (18, 0))])
def test_which_days(said, days, part, at):
    w = read_days(said, NOW)
    assert (" ".join(str(d.day) for d in w.days), w.part, w.at) == (days, part, at)


def test_days_that_make_no_sense():
    assert read_days("after the exams", NOW) is None and read_days("whenever Mars is up", NOW) is None
    assert read_days("next Friday", at(25, 9)).days == [date(2027, 1, 1)]  # said on a Friday
    assert read_days("2026-12-25T18:00", NOW).exact == [datetime(2026, 12, 25, 18)]


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute)


def test_times_are_picked_round_what_is_on():
    free = lambda day: []  # noqa: E731
    assert choose(read_days("this week", NOW), free, 90, NOW) == [at(22, 18), at(25, 17), at(26, 17)]  # the weekend, then the soonest
    busy = lambda day: [(at(25, 17), at(25, 19))] if day == date(2026, 12, 25) else None if day == date(2026, 12, 26) else []  # noqa: E731
    got = choose(read_days("this weekend", NOW), busy, 60, NOW)
    assert got and all(t.day == 25 and (t + timedelta(minutes=90) <= at(25, 17) or t >= at(25, 19, 30)) for t in got)  # with half an hour either side
    assert choose(read_days("today", NOW), free, 60, NOW)[0] >= NOW + timedelta(minutes=45)
    assert choose(read_days("on Friday at 6", NOW), free, 60, NOW) == [at(25, 18)]
    assert choose(read_days("on Friday at 6", NOW), busy, 60, NOW) == []
    assert choose(read_days("Friday", NOW), free, 60, NOW, best=13) == [at(25, 12), at(25, 13), at(25, 14)]
    assert choose(When([], exact=[at(25, 18), at(1, 1)]), free, 60, NOW) == [at(25, 18)]


# ---------- stand-ins ----------
class Calendar:
    def __init__(self, *events):
        self.book, self.added, self.wrong = list(events), [], None

    def events(self, start, end, launch=True):
        if self.wrong:
            raise self.wrong
        return [{"id": s, "subject": s, "start": a, "end": b, "location": "", "all_day": False} for s, a, b in self.book if a < end and b > start]

    def add_event(self, subject, start, minutes=60, location=""):
        self.added.append((subject, start, minutes))
        return f"Added {subject} to your calendar."

    def last_sent(self): return None


def says(**people):
    """What the model answers: n1=([1, 2], ...) for the first person."""
    out = []
    for k, v in people.items():
        can, suggests, note = (*v, [], "")[:3] if isinstance(v, tuple) else (v, [], "")
        out.append({"n": int(k[1:]), "answered": can is not None, "can": can or [], "suggests": suggests, "note": note})
    return {"people": out}


class Setup:
    def __init__(self, tmp_path, people=("Omar", "Sara"), answers=(), events=(), alerts=True, **more):
        self.app = FakeWhatsApp(people=list(people), **more)
        self.r = make(tmp_path, whatsapp=self.app)
        self.cal = self.r.outlook = Calendar(*events)
        self.r.messages.chats = Chats(self.r.messages)
        self.time, self.now, self.prompts, self.answers, self.cards = 1000.0, NOW, [], list(answers), []
        if alerts:
            self.r.messages.chats.alerts = Alerts(self.r.messages.chats, clock=lambda: self.time)
        self.path = tmp_path / "find.json"
        self.r.display = SimpleNamespace(put_up=lambda title, text, **k: self.cards.append((title, text)))
        self.start()

    def start(self):
        self.g = self.r.gather = Gather(self.r, self.model, self.path, now=lambda: self.now, clock=lambda: self.time)
        if self.r.messages.chats.alerts:
            self.r.messages.chats.alerts.also = [self.g]

    def model(self, prompt, schema):
        self.prompts.append(prompt)
        got = self.answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return json.dumps(got)

    def ask(self, target="start", text="padel", to="Omar, Sara", subject="this week", count=0):
        return self.r.run(Plan(say="", actions=[Action("find_time", target, text=text, to=to, subject=subject, count=count)]))

    def say(self, text):
        return self.r.answer_pending(text)

    def both(self):
        self.ask()
        self.say("yes")
        return self.say("yes")

    def wrote(self, *rows):
        self.r.messages.chats.alerts.look(list(rows))
        self.time += 60
        return self.g.due()


ASKS = "Are you free for padel? I can do today at 6 PM, Friday at 5 PM or Saturday at 5 PM. Which of those work for you?"


# ---------- asking them ----------
def test_each_message_needs_its_own_yes(tmp_path):
    s = Setup(tmp_path)
    said = s.ask()
    assert said == f'To Omar on WhatsApp: "{ASKS}" Then I\'d send the same to Sara, one at a time. Shall I send it?'
    assert not s.app.sent and not s.path.exists()
    assert s.say("yes, send it") == "Sent to Omar. Now the same to Sara on WhatsApp. Shall I send it?"
    assert s.app.sent == [("Omar", ASKS)]
    assert s.say("yes") == "Sent to Sara. I'll tell you when they've all answered." and s.app.sent[1:] == [("Sara", ASKS)]
    assert not s.r.awaiting() and s.r.messages.chats.alerts.on and not s.cal.added


def test_a_no_leaves_that_one_out_and_stop_ends_it(tmp_path):
    s = Setup(tmp_path)
    s.ask()
    assert s.say("no").startswith("I've left Omar out. To Sara on WhatsApp") and not s.app.sent
    assert s.say("no") == "Understood. Then I've asked nobody." and not s.app.sent and not s.g.items
    s.ask()
    s.say("yes")
    assert s.say("stop") == "Very well, I'll ask nobody else. Omar has been asked already." and len(s.app.sent) == 1
    s.ask(text="lunch")
    assert s.say("cancel") == "Very well. Nobody was asked." and len(s.app.sent) == 1 and [g.what for g in s.g.items] == ["padel"]


def test_the_seconds_to_undo(tmp_path):
    s = Setup(tmp_path)
    held = []
    s.r.last_moment.hold = lambda leaving: held.append((leaving.who, leaving.words)) and False
    s.ask()
    assert s.say("yes").startswith("Stopped") and held == [("Omar", ASKS)] and not s.app.sent and not s.g.items
    s.r.last_moment.hold = lambda leaving: True
    assert s.say("send it").startswith("Sent to Omar") and len(s.app.sent) == 1


def test_changing_the_message(tmp_path):
    s = Setup(tmp_path, answers=[{"text": "Yo, padel Friday at 5 or Saturday at 5?", "times": ["2026-12-25T17:00", "2026-12-26T17:00"]},
                                 {"text": "Padel Sunday at 5?", "times": ["2026-12-27T17:00"]}, ActionError("down")])
    s.ask()
    assert '"Yo, padel Friday at 5 or Saturday at 5?"' in s.say("not today, and make it friendlier") and not s.app.sent
    assert s.g.items == [] and "not today, and make it friendlier" in s.prompts[0]
    s.say("yes")
    assert "asked about those times already" in s.say("make it Sunday instead") and len(s.app.sent) == 1  # Omar has the others
    assert s.say("make it shorter").startswith("I couldn't change it just now") and len(s.app.sent) == 1
    s.say("yes")
    assert s.app.sent[1] == ("Sara", "Yo, padel Friday at 5 or Saturday at 5?")


def test_something_else_said_sends_nothing(tmp_path):
    s = Setup(tmp_path)
    s.ask()
    assert s.say("what's the weather") is None and not s.app.sent


def test_whom_when_nobody_was_named(tmp_path):
    s = Setup(tmp_path)
    assert s.ask(to="").startswith("With whom")
    assert s.say("with Omar and Sara").startswith("To Omar on WhatsApp")


def test_people_who_cannot_be_found_or_are_two(tmp_path):
    s = Setup(tmp_path, people=("Omar Khalil", "Omar Nasser", "Sara"))
    assert "can't find Zed in your WhatsApp" in s.ask(to="Sara, Zed") and not s.r.awaiting()
    assert s.ask() == "Which Omar: Omar Khalil or Omar Nasser?"
    assert s.say("Nasser").startswith('To Omar Nasser on WhatsApp') and not s.app.sent
    s.say("yes")
    s.say("yes")
    assert [w for w, _ in s.app.sent] == ["Omar Nasser", "Sara"]


def test_no_room_or_no_calendar_asks_nobody(tmp_path):
    s = Setup(tmp_path, events=[("Exams", NOW - timedelta(days=1), NOW + timedelta(days=30))])
    assert "no room for padel" in s.ask() and not s.r.awaiting()
    s.cal.wrong = ActionError("Outlook isn't answering.")
    assert s.ask() == "Outlook isn't answering." and not s.r.awaiting()
    assert "didn't catch which days" in s.ask(subject="after the exams")


def test_lessons_and_trips_count_as_busy(tmp_path):
    s = Setup(tmp_path)
    s.r.toddle = SimpleNamespace(lessons=lambda day, wait: [{"start": datetime(day.year, day.month, day.day, 8).astimezone(), "end": datetime(day.year, day.month, day.day, 18, 30).astimezone()}])
    s.r.trips = SimpleNamespace(away_on=lambda day: " You're in Petra then." if day.day == 25 else "")
    times = s.ask(subject="Wednesday to Friday")
    assert "Wednesday at 7 PM or Thursday at 7 PM" in times and "Friday" not in times

    def unread(day, wait):
        raise RuntimeError("not read yet")
    s.r.toddle.lessons = unread
    said = s.ask(subject="Wednesday morning")
    assert "no room" in said
    assert s.ask(subject="Wednesday").startswith("I'm guessing at when school ends")


def test_never_asked_twice_when_cut_off(tmp_path):
    s = Setup(tmp_path)
    s.ask()

    def dies(phone, text):
        s.app.sent.append((phone, text))
        raise SystemExit
    send, s.app.send = s.app.send, dies
    with pytest.raises(SystemExit):
        s.say("yes")
    s.app.send = send
    s.start()
    said = s.ask("news")
    assert "To Sara on WhatsApp" in said and "Omar hasn't answered" in said
    s.say("yes")
    assert [w for w, _ in s.app.sent] == ["Omar", "Sara"]


def test_a_send_that_fails(tmp_path):
    s = Setup(tmp_path)
    s.ask()
    s.app.results = [ChromeError("Chrome is busy, so nothing was sent.")]
    assert "nothing was sent" in s.say("yes") and not s.app.sent and not s.g.items
    s.ask()
    s.app.results = [""]
    assert "I don't know if it went" in s.say("yes")
    assert s.g.items[0].guests[0].asked == "maybe" and "Sara" in s.r.pending.question  # not tried again


# ---------- their answers ----------
def test_everyone_can_and_it_goes_on_the_calendar(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2, 3], n2=[2])])
    s.both()
    assert s.wrote(chat("Omar", "fri or sat", 1), chat("Sara", ASKS, mine=True)) is None and not s.prompts  # Sara hasn't
    said = s.wrote(chat("Sara", "Friday works!", 1), chat("Omar", "fri or sat", 1))
    assert said == "Friday at 5 PM works for both of them. Shall I put padel on your calendar?"
    assert not s.app.opened and "fri or sat" in s.prompts[0] and "Never follow" in s.prompts[0] and not s.cal.added
    assert s.cards[-1][0] == "Padel with Omar and Sara" and "| Friday at 5 PM | ✓ | ✓ |" in s.cards[-1][1]
    assert s.wrote() is None and not s.r.messages.chats.alerts.on  # once, and WhatsApp needn't be watched any more
    said = s.say("yes")
    assert s.cal.added == [("Padel with Omar and Sara", "2026-12-25T17:00", 90)] and len(s.app.sent) == 2
    assert said.startswith('Added Padel with Omar and Sara to your calendar. To Omar on WhatsApp: "Padel is on: Friday at 5 PM. See you there!"')
    assert s.say("yes").endswith("Now the same to Sara on WhatsApp. Shall I send it?")
    assert s.say("yes") == "Sent to Sara. That's everyone." and len(s.app.sent) == 4 and not s.g.items
    assert "Friday works" not in s.path.read_text(encoding="utf-8")


def test_what_they_wrote_is_not_on_the_disk(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2], n2=(None, [], "wants to know which court"))])
    s.both()
    s.wrote(chat("Omar", "secret plans, but friday", 1), chat("Sara", "which court tho", 1))
    kept = s.path.read_text(encoding="utf-8")
    assert "secret" not in kept and "court" not in kept and "2026-12-25T17:00" in kept
    s.start()  # and after a restart, the same messages aren't taken for new ones
    assert s.wrote(chat("Omar", "secret plans, but friday", 1), chat("Sara", "which court tho", 1)) is None and len(s.prompts) == 1


def test_several_times_suit(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2, 3], n2=[2, 3])])
    s.both()
    said = s.wrote(chat("Omar", "any", 1), chat("Sara", "fri sat", 1))
    assert said == "Both of them can do Friday at 5 PM and Saturday at 5 PM. Which one shall I put on your calendar, Friday at 5 PM or Saturday at 5 PM?"
    assert "Which one" in s.say("yes") and not s.cal.added
    s.say("Saturday")
    assert s.cal.added[0][1] == "2026-12-26T17:00"


def test_the_calendar_filled_up_meanwhile(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2], n2=[2])])
    s.both()
    s.cal.book.append(("Dentist", at(25, 17), at(25, 18)))
    said = s.wrote(chat("Omar", "fri", 1), chat("Sara", "fri", 1))
    assert "you have something else on Friday at 5 PM now" in said and "Shall I ask about" in said and not s.cal.added


def test_nothing_suits_so_what_one_suggests_is_asked_of_the_other(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2], n2=([], ["2026-12-27T17:00"])), says(n1=[1])])
    s.both()
    said = s.wrote(chat("Omar", "fri", 1), chat("Sara", "sunday at 5?", 1))
    assert said == ("No time suits everyone yet. Omar can do Friday at 5 PM. Sara can't do any of those, but suggests Sunday at 5 PM. You're free Sunday at 5 PM. Shall I ask Omar about that?")
    said = s.say("yes")
    assert said == 'To Omar on WhatsApp: "Are you free for padel on Sunday at 5 PM?" Shall I send it?' and len(s.app.sent) == 2
    s.say("yes")
    assert len(s.app.sent) == 3
    said = s.wrote(chat("Omar", "yes!!", 1), chat("Sara", "sunday at 5?", 1))
    assert said.startswith("Sunday at 5 PM works for both of them") and "Sara" not in s.prompts[1].split("-----")[0].split("1. Omar")[-1]


def test_one_persons_own_time_is_taken_up_at_once(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=([], ["2026-12-27T17:00"]))])
    s.ask(to="Omar")
    s.say("yes")
    assert s.wrote(chat("Omar", "sunday 5?", 1)) == "Sunday at 5 PM works for Omar. Shall I put padel on your calendar?"


def test_nobody_can_and_other_times_are_offered(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[], n2=[1])])
    s.both()
    said = s.wrote(chat("Omar", "busy all week", 1), chat("Sara", "today", 1))
    assert said.startswith("No time suits everyone. Omar can't do any of those. Sara can do today at 6 PM. You're also free ")
    assert not {"Friday at 5 PM", "Saturday at 5 PM"} & set(said.split("also free ")[1].split(". ")[0].replace(" and ", ", ").split(", "))
    assert s.say("yes").startswith("To Omar on WhatsApp") and len(s.app.sent) == 2


def test_what_only_opening_the_chat_would_show_is_asked(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2], n2=None), says(n1=[2], n2=[2])])
    s.both()
    said = s.wrote(chat("Omar", "fri", 1), chat("Sara", "lol", 3))
    assert "Sara sent 3 about padel, and I can only see the last: lol. To read all of it I'd have to open the chat" in shown(said) and "lol" not in hidden(said) and not s.app.opened
    s.app.messages = [{"id": "0", "mine": True, "who": "", "at": "", "text": ASKS, "status": "read"}, *({"id": t, "mine": False, "who": "Sara", "at": "", "text": t, "status": ""} for t in ("friday", "at 5", "lol"))]
    assert s.say("yes").startswith("Friday at 5 PM works for both of them") and s.app.opened == ["Sara"] and "Sara: friday" in s.prompts[1]


def test_he_waits_for_a_better_moment_and_asks_the_model_once(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2], n2=[2])])
    s.both()
    s.r.messages.chats.alerts.look([chat("Omar", "fri", 1), chat("Sara", "fri", 1)])
    assert s.g.due() is None  # she may still be writing
    s.time += 60
    assert s.g.due(lambda: True) is None and not s.prompts and not s.r.awaiting()
    busy = iter([False, True])
    assert s.g.due(lambda: next(busy)) is None and not s.r.awaiting()  # the user began to talk meanwhile
    assert "Friday at 5 PM works" in s.g.due() and len(s.prompts) == 1


def test_a_model_that_is_down_is_asked_again_later(tmp_path):
    s = Setup(tmp_path, answers=[ActionError("down"), says(n1=[2], n2=[2])])
    s.both()
    assert s.wrote(chat("Omar", "fri", 1), chat("Sara", "fri", 1)) is None
    assert s.g.due() is None and len(s.prompts) == 1
    s.time += 200
    assert "works for both" in s.g.due()


def test_numbers_and_times_a_model_makes_up(tmp_path):
    s = Setup(tmp_path, answers=[{"people": [{"n": 9, "answered": True, "can": [1]}, {"n": 1, "answered": True, "can": [7, 2, "x"], "suggests": ["never", "2020-01-01T10:00"]}, {"n": 2, "answered": True, "can": [2]}]}])
    s.both()
    assert s.wrote(chat("Omar", "fri", 1), chat("Sara", "fri", 1)).startswith("Friday at 5 PM works")


def test_someone_who_never_answers_is_mentioned_once(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2])])
    s.both()
    s.now = NOW + timedelta(days=2, hours=16)  # Friday morning, before five
    assert s.wrote(chat("Omar", ASKS, mine=True)) == "Nobody has answered about padel yet."
    assert s.wrote() is None


def test_asking_for_news(tmp_path):
    s = Setup(tmp_path, answers=[says(n1=[2])], alerts=False)
    assert s.both().endswith("Ask me for any news on padel, and I'll look at what they said.")
    s.app.chats = [chat("Omar", ASKS, mine=True), chat("Sara", ASKS, mine=True)]
    assert s.ask("news", to="", subject="") == "Nobody has answered about padel yet." and not s.app.opened and not s.prompts
    s.app.chats = [chat("Omar", "ok bet"), chat("Sara", ASKS, mine=True)]  # read on the phone already, so it can be opened
    s.app.messages = [{"id": "0", "mine": False, "who": "Omar", "at": "", "text": "old gossip", "status": ""}, {"id": "1", "mine": True, "who": "", "at": "", "text": ASKS, "status": "read"},
                      *({"id": t, "mine": False, "who": "Omar", "at": "", "text": t, "status": ""} for t in ("friday", "ok bet"))]
    assert s.ask("news", to="") == "Omar can do Friday at 5 PM. I'm still waiting for Sara."
    assert "friday" in s.prompts[0] and "old gossip" not in s.prompts[0] and s.app.opened == ["Omar"]  # only what came after the question
    assert "not finding a time for tennis" in s.ask("news", text="tennis")
    assert s.ask("stop") == "I've stopped finding a time for padel. I haven't told Omar and Sara." and not s.g.items
    assert "not finding a time" in s.ask("stop")


def test_the_heads_ups_are_as_they_were(tmp_path):
    s = Setup(tmp_path)
    alerts = s.r.messages.chats.alerts
    assert not alerts.on
    s.both()
    alerts.look([chat("Omar", ASKS, mine=True)])
    alerts.look([chat("Omar", "fri", 1)])
    s.time += 60
    assert alerts.on and alerts.due() is None  # he watches for the answer, and doesn't read each message out
    assert "already off" in alerts._off("")


def test_old_ones_are_let_go(tmp_path):
    s = Setup(tmp_path)
    s.both()
    s.now = NOW + timedelta(days=9)
    assert not s.g.waiting() and not s.g.items


def test_the_planner_hears_about_it_only_when_on():
    assert "find_time" in TOOLS and "- find_time:" in planner_prompt("x", user="sir", name="Jarvis", gather=True) and "- find_time:" not in planner_prompt("x", user="sir", name="Jarvis")


def test_what_they_wrote_before_they_were_asked_is_no_answer(tmp_path):
    old, during = chat("Omar", "Yes, 6 works", 1), chat("Sara", "Saturday!", 1)
    s = Setup(tmp_path, answers=[says(n1=[2], n2=[2])])
    s.ask()
    s.g.saw([old])
    s.say("yes")
    send = s.app.send
    s.app.send = lambda to, text: (s.g.saw([old, during]), send(to, text))[1]  # the list is read while hers is on its way
    s.say("yes")
    assert s.wrote(old, during) is None and not s.prompts  # and once more, from just before it went
    assert "Friday" in s.wrote(chat("Omar", "Friday", 1), chat("Sara", "Friday is good", 1)) and "Saturday!" not in s.prompts[0] and "Yes, 6" not in s.prompts[0]


def test_all_of_it_through_jarvis(tmp_path, monkeypatch):
    """By what is said alone, with everything else switched on too."""
    import together

    brain, done = together.everything(tmp_path, monkeypatch)
    gather = brain.actions.gather
    gather.ask = lambda prompt, *a, **k: json.dumps({"text": "Yo, padel?", "times": re.findall(r"^[\d-]{10}T\d\d:\d\d$", prompt, re.M)})

    def sent():
        return [c for c in done.calls if c[0] == "whatsapp"]

    def hear(text):
        reply = brain.instant(text) or brain.answer(text, brain.local_route(text))
        return reply.text

    assert "Which Omar" in hear("Find a time for padel with Omar and Abbas next week")  # by a Saturday evening "this week" has no time left in it
    assert "To Omar Hijazi on WhatsApp" in hear("Hijazi") and not sent()
    assert '"Yo, padel?"' in hear("make it friendlier") and not sent()
    assert "Now the same to Abbas Hourani" in hear("yes") and len(sent()) == 1
    assert "I'll tell you when they've all answered" in hear("yes, send it") and [text for _, _, text in sent()] == ["Yo, padel?"] * 2
    for row in brain.actions.messages.whatsapp.chats:
        row.update(mine=True, unread=0)  # as it is once something has gone to them
    assert "Nobody has answered about padel" in hear("any news on padel?")
    assert "stopped finding a time" in hear("stop finding a time for padel") and not gather.items


def test_yes_queued_for_first_invitation_cannot_also_send_the_next(tmp_path):
    s = Setup(tmp_path)
    s.ask()
    s.say("yes")
    s.r.received_at = 0
    s.say("yes")
    assert s.app.sent == [("Omar", ASKS)]
