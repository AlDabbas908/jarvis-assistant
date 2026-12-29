"""Splitting bills with friends: who owes whom, paying back, and reminders that wait for a yes (bills.py). Every name here is made up."""
import json
from datetime import datetime, timedelta

import pytest

import together
from test_messages import FakeWhatsApp

from jarvis.actions import ActionError, Plan, planner_prompt
from jarvis.actions.runner import Action
from jarvis.bills import ME, Bills, _in_words, _marked, money, shares

NOW = datetime(2026, 11, 4, 9, 0)  # a Wednesday
DINNER = "I paid 40 for dinner with Omar and Sara"
WHOLE = "I paid 40 for dinner with Omar Khalil and Sara"


class Clock:
    def __init__(self, at=NOW):
        self.at = at

    def __call__(self):
        return self.at


def made(*said, file=None, coin="JOD", clock=None):
    clock = clock or Clock()
    b = Bills(file, coin=coin, now=clock, clock=lambda: clock.at.timestamp())
    for s in said:
        assert b.handle(s), s
    return b


def owes(b):
    """{name: what they owe}, in the usual currency."""
    return {n: s.get("JOD", 0) / 100 for n, s in b.balances().items()}


def last(b):
    return list(b.kept.values())[-1]


# ---------- noting a bill ----------
@pytest.mark.parametrize("said, open_, what", [
    (DINNER, {"Omar": 13.33, "Sara": 13.33}, "dinner"),
    ("Hey Jarvis, I just paid 40 dinars for dinner with Omar and Sara.", {"Omar": 13.33, "Sara": 13.33}, "dinner"),
    ("i paid 40 for dinner with omar and sara", {"Omar": 13.33, "Sara": 13.33}, "dinner"),
    ("I paid for dinner with Omar and Sara, it was 40 dinars", {"Omar": 13.33, "Sara": 13.33}, "dinner"),
    ("I paid forty dinars for dinner with Omar and split it with him", {"Omar": 20}, "dinner"),
    ("I paid 60 for dinner, split between me, Omar and Sara", {"Omar": 20, "Sara": 20}, "dinner"),
    ("I paid 60 for the taxi and split it with Omar and Sara", {"Omar": 20, "Sara": 20}, "the taxi"),
    ("dinner was 60, I paid, split it with Omar and Sara", {"Omar": 20, "Sara": 20}, "dinner"),
    ("split 60 with Omar and Sara", {"Omar": 20, "Sara": 20}, ""),
    ("I spent thirty dinars on pizza with my brother", {"your brother": 15}, "pizza"),
    ("I paid 40 for Omar and Sara", {"Omar": 20, "Sara": 20}, ""),  # for the two of them alone
    ("I paid 12 each for Omar and Sara", {"Omar": 12, "Sara": 12}, ""),
    ("I paid 40 for dinner with Omar plus a 10% tip", {"Omar": 22}, "dinner"),
    ("I paid 40 for dinner with Omar and Sara, Omar had 15", {"Omar": 15, "Sara": 12.5}, "dinner"),
    ("I paid 40 for dinner with Omar and Sara. Omar's was 15 and mine was 10", {"Omar": 15, "Sara": 15}, "dinner"),
    ("Omar paid 12 for the taxi with me", {"Omar": -6}, "the taxi"),
    ("Omar paid 30 for lunch with me and Sara", {"Omar": -10}, "lunch"),
    ("Omar paid 30 for me", {"Omar": -30}, ""),
    ("Omar owes me 20 for the ticket", {"Omar": 20}, "the ticket"),
    ("remember that Omar owes me 20", {"Omar": 20}, ""),
    ("Omar and Sara owe me five dinars each", {"Omar": 5, "Sara": 5}, ""),
    ("I owe Sara 15", {"Sara": -15}, ""),
    ("I lent Omar a hundred and twenty dinars", {"Omar": 120}, ""),
    ("I borrowed 7.50 from Omar for coffee", {"Omar": -7.5}, "coffee"),
])
def test_who_owes_what_from_one_sentence(said, open_, what):
    b = Bills(coin="JOD", now=Clock(), clock=lambda: 0)
    assert bool(b.handle(said)) == bool(open_)
    assert owes(b) == open_ and (not open_ or last(b)["what"] == what)


def test_the_shares_always_add_up_to_the_bill():
    for total in (1, 100, 1000, 4000, 9999):
        for heads in ([ME, "Omar"], [ME, "Omar", "Sara"], ["Omar", "Sara", "Layla"], [ME, *"ABCDEF"]):
            for coin in ("JOD", "JPY"):
                assert sum(shares({"kind": "bill", "by": ME, "total": total, "coin": coin, "heads": heads, "own": {}}).values()) == total


def test_the_day_it_was():
    for said, day in (("I paid 40 for dinner with Omar last night", "2026-11-03"), ("I paid 40 for dinner with Omar on Monday", "2026-11-02"), ("I paid 40 for dinner with Omar on Wednesday", "2026-10-28"), ("I paid 40 for dinner with Omar today", "2026-11-04")):
        b = made(said)
        assert last(b)["day"] == day and last(b)["what"] == "dinner", said


@pytest.mark.parametrize("said", [
    "I paid 40 for dinner", "I paid 40 for dinner with my card", "I paid 40 for dinner with Visa", "I paid 10 for Netflix", "I paid Khalid 10", "Omar paid me 10",
    "who owes what?", "what does Omar owe me?", "what do I owe Omar?", "split the work", "remind Omar to bring the ball", "what's 40 split three ways", "how much is 40 dollars in dinars",
    "Omar and I are going to dinner at 7", "message Omar I paid 40 for dinner", "Microsoft paid 69 billion for Activision", "should I have paid 40 for dinner with Omar?", "how much did I spend on food?",
    "Omar is 15", "add Layla to the group project", "it was 45", "Omar was there too", "delete the electricity bill", "I paid attention in class with Omar", "how much do I owe on my credit card", "set a timer for 10 minutes with Omar",
    "I'm meeting Omar and Sara for dinner at 8", "remind me that Omar owes me 20", "tell Omar he owes me 20",
])
def test_what_is_not_a_shared_bill_is_left_alone(said):
    b = Bills(coin="JOD", now=Clock(), clock=lambda: 0)
    assert b.handle(said) is None and b.asked(said) is None and not b.kept


def test_names_he_would_need():
    for said in ("I paid 40 for dinner with two friends", "I paid 40 for dinner with Omar and two friends", "I paid 40 for lunch with some friends"):
        b = Bills(now=Clock(), clock=lambda: 0)
        assert "their names" in b.handle(said) and not b.kept


def test_shares_that_do_not_add_up_are_not_noted():
    b = Bills(coin="JOD", now=Clock(), clock=lambda: 0)
    assert "come to 25 dinars" in b.handle("I paid 40 for dinner with Omar, Omar had 15 and I had 10") and not b.kept
    assert "on the bill" in b.handle("I paid 40 for dinner with Omar, Layla had 15") and not b.kept


def test_amounts():
    assert [_in_words(w) for w in ("forty", "twenty five", "a hundred and twenty", "two thousand five hundred", "twelve and a half", "three point five", "three point two five")] == [40, 25, 120, 2500, 12.5, 3.5, 3.25]
    assert _in_words("twelve fifty") is None and _in_words("five forty") is None
    assert _marked("$45.50 and 1,200 euros and 3 JDs") == ("¤0 and ¤1 and ¤2", [(4550, "USD"), (120000, "EUR"), (300, "JOD")])
    assert not _marked("2 friends, 3 ways, 10%, 7 pm, 5th, on 2 November, 8:30")[1]
    assert (money(1333, "JOD"), money(100, "JOD"), money(120000, "EUR"), money(4000, "")) == ("13.33 dinars", "1 dinar", "1,200 euros", "40")


def test_currencies_are_kept_apart():
    b = made(DINNER, "Omar owes me 10 euros")
    assert b.balances()["Omar"] == {"JOD": 1333, "EUR": 1000}
    assert "13.33 dinars and 10 euros" in b.handle("how much does Omar owe me?")
    b.handle("Omar paid me 10 euros")
    assert b.balances()["Omar"] == {"JOD": 1333}
    b = made("I paid 40 euros for dinner with Omar", "Omar paid me 5", coin="")
    assert b.balances() == {"Omar": {"EUR": 1500}}
    b = made(DINNER, coin="")
    b.home = lambda: "JOD"
    b.handle("I owe Layla 5")
    assert b.balances()["Omar"] == {"": 1333} and b.balances()["Layla"] == {"JOD": -500}


# ---------- a question of his ----------
def test_he_asks_who_was_there_and_how_much():
    b = made(DINNER)
    assert "just you and Omar" in b.handle("Omar paid 30 for lunch") and len(b.kept) == 1
    assert "You owe Omar 15 dinars" in b.handle("just the two of us")
    b.handle("Omar paid 30 for the taxi")
    assert "10 dinars" in b.handle("Sara was there too") and last(b)["heads"] == ["Omar", ME, "Sara"]
    assert "How much" in b.handle("split the bill with Omar and Sara")
    assert "20 dinars each" in b.handle("60") and len(b.kept) == 4


def test_an_answer_to_something_else_is_left_alone():
    clock = Clock()
    for said in ("play some Drake", "never mind", "Alright", "Hey Friday", "what's the weather?", "open Spotify and Word", "yes", "no"):
        b = made(DINNER, "Omar paid 30 for lunch", clock=clock)
        assert b.handle(said) is None and len(b.kept) == 1, said
    b = made(DINNER, "Omar paid 30 for lunch", clock=clock)
    clock.at += timedelta(minutes=5)
    assert b.handle("just us") is None


# ---------- putting it right ----------
def test_the_last_bill_can_be_put_right():
    clock = Clock()
    b = made(DINNER, clock=clock)
    assert "15 dinars each" in b.handle("no, it was 45") and "11.25 dinars each" in b.handle("Layla was there too")
    b.handle("Sara wasn't there")
    assert owes(b) == {"Omar": 15, "Layla": 15}
    b.handle("make it 60 dollars")
    assert b.balances() == {"Omar": {"USD": 2000}, "Layla": {"USD": 2000}} and len(b.kept) == 1
    assert "nobody left" in b.handle("Omar and Layla weren't there")
    clock.at += timedelta(minutes=10)
    assert b.handle("it was 50") is None and b.handle("Nadia was there too") is None and b.handle("delete that") is None
    assert "off the count" in b.handle("delete the dinner bill") and not b.kept


def test_make_it_six_is_only_about_a_bill_straight_after_it():
    b = made(DINNER)
    b.still = lambda said: False  # he has said something else since
    for said in ("make it 6", "cancel that", "add Layla", "it was 45"):
        assert b.handle(said) is None, said
    b = made(DINNER)
    assert b.handle("It's 2026.") is None and b.handle("Add Omar's Jarvis please") is None


def test_family():
    b = made("I paid 30 for lunch with my brother Khalid and my sister")
    assert owes(b) == {"Khalid": 10, "your sister": 10}
    assert "Your sister owes you 10 dinars" in b.handle("how much does my sister owe me?")
    assert b.letter("your sister").startswith("Hey, just") and b.letter("Khalid").startswith("Hey Khalid, just")
    b.handle("my sister paid me back")
    assert owes(b) == {"Khalid": 10}


# ---------- paying back ----------
def test_paying_back():
    b = made(DINNER, "I owe Layla 10")
    assert "even" in b.handle("Omar paid me back") and "still owes you 3.33" in b.handle("Sara gave me 10 back")
    assert "still owe Layla 6" in b.handle("I paid Layla 4") and "even" in b.handle("I've paid Layla back")
    assert owes(b) == {"Sara": 3.33}
    b.handle("Sara paid me 5")
    assert owes(b) == {"Sara": -1.67}  # too much, so it is the other way round now
    assert "nothing to pay back" in b.handle("Sara paid me back") and b.handle("Omar paid me 10") is None
    assert "nothing is open with Sara" in b.handle("Sara and I are even") and not owes(b)


def test_paying_back_one_bill_or_everything():
    b = made(DINNER, "I paid 10 for the taxi with Omar")
    b.handle("Omar paid me back for the taxi")
    assert owes(b) == {"Omar": 13.33, "Sara": 13.33}
    assert "nothing open for the cinema" in b.handle("Omar paid me back for the cinema")
    b.handle("everyone's paid me back")
    assert not owes(b)
    b = made(DINNER)
    b.handle("he paid me back") and pytest.fail("he could be either of them")
    b = made("I paid 40 for dinner with Omar", "he paid me back")
    assert not owes(b)
    b = made(DINNER, "Omar doesn't have to pay me back")
    assert owes(b) == {"Sara": 13.33}


# ---------- telling ----------
def test_who_owes_me():
    b = Bills(coin="JOD", now=Clock(), clock=lambda: 0)
    assert "Tell me when you pay" in b.handle("who owes me?") and "Tell me when somebody pays" in b.handle("who do I owe?")
    b.handle(DINNER)
    b.handle("Layla paid 12 for the taxi with me")
    for said in ("Who owes me?", "who still owes me money", "does anyone owe me anything?", "how much am I owed", "who hasn't paid me back yet?"):
        got = b.handle(said)
        assert "Omar owes you 13.33 dinars for dinner" in got and "26.66 dinars in all" in got and "you owe Layla 6 dinars" in got.replace("You", "you"), said
    assert b.handle("who do I owe?").startswith("You owe Layla 6 dinars for the taxi")
    assert "6 dinars" in b.handle("how much do I owe Layla?") and "13.33" in b.handle("has Omar paid me back?")
    assert "Nothing that I know of" in b.handle("how much does Khalid owe me?")
    assert b.handle("show me the shared bills") and "### Omar owes you 13.33 dinars" in b.card["text"]
    assert b.card["private"]


def test_two_of_one_name():
    b = made("I paid 40 for dinner with Omar", "Omar Khalil owes me 5")
    assert owes(b) == {"Omar Khalil": 25}  # the same one, now under his whole name
    b.handle("I paid 10 for tea with Omar Haddad")
    assert owes(b) == {"Omar Khalil": 25, "Omar Haddad": 5}
    assert "Which Omar" in b.handle("Omar paid me back") and "Which Omar" in b.handle("I paid 10 for tea with Omar") and len(b.kept) == 3


# ---------- kept ----------
def test_it_is_kept(tmp_path):
    file = tmp_path / "bills.json"
    b = made(DINNER, "Omar paid me 3", file=file)
    assert Bills(file).kept == b.kept
    file.write_text("{nonsense", encoding="utf-8")
    assert not Bills(file).kept and file.with_suffix(".unreadable").exists()
    good = {"kind": "bill", "by": ME, "total": 400, "coin": "JOD", "what": "", "day": "2026-11-04", "heads": [ME, "Omar"], "own": {}}
    file.write_text(json.dumps({"kept": {"1": good, "2": {**good, "total": "x"}, "3": {**good, "heads": []}, "4": {**good, "own": {"Omar": 500}}, "5": {**good, "kind": "paid", "to": ME}, "6": 7}}), encoding="utf-8")
    assert set(Bills(file).kept) == {"1"}


# ---------- the whole of Jarvis ----------
@pytest.fixture
def friends(tmp_path, monkeypatch):
    """Jarvis with everything on, and a WhatsApp of made-up people."""
    brain, _ = together.everything(tmp_path, monkeypatch)
    wa = brain.actions.messages.whatsapp = FakeWhatsApp(people=["Omar Khalil", "Sara"])
    brain.actions.messages.contacts.all = lambda: []
    brain.actions.messages.contacts.save = lambda person: None
    brain.bills.coin = "JOD"
    return brain, wa


def ask(brain, text):
    """As it goes: at once, or as an action."""
    reply = brain.instant(text)
    return reply or brain.answer(text, brain.route(text))


def test_each_reminder_waits_for_its_own_yes(friends):
    brain, wa = friends
    assert ask(brain, WHOLE).details["local"] == "bills" and "26.66" in ask(brain, "who owes me?").text
    said = ask(brain, "remind everyone who owes me").text
    assert "2 to write to" in said and "Hey Omar" in said and "13.33 dinars for dinner" in said and said.endswith("Shall I send it?") and not wa.sent
    said = ask(brain, "yes").text
    assert [n for n, _ in wa.sent] == ["Omar Khalil"] and "Hey Sara" in said and said.endswith("Shall I send it?")
    ask(brain, "no")
    assert len(wa.sent) == 1 and not brain.actions.awaiting()
    assert "Hey Sara" in ask(brain, "remind Sara to pay me back").text
    ask(brain, "no")
    ask(brain, "Sara paid me back")
    assert "nothing to remind" in ask(brain, "remind Sara to pay me back").text and len(wa.sent) == 1


def test_always_allow_never_answers_for_a_reminder(friends):
    brain, wa = friends
    ask(brain, WHOLE)
    brain.always_allow._begin(timedelta(0))
    assert brain.always_allow.on
    said = ask(brain, "ask Sara for my money back").text
    assert "Shall I send it?" in said and brain.actions.awaiting() and not wa.sent and not brain.actions.pending.allow
    brain.actions.run(Plan(actions=[Action("message", "whatsapp", to="Sara", text="Hey, my money please!")]))  # put another way by a model
    assert brain.actions.awaiting() and not brain.actions.pending.allow and not wa.sent
    ask(brain, "yes")
    assert len(wa.sent) == 1
    brain.actions.run(Plan(actions=[Action("message", "whatsapp", to="Sara", text="Padel?")]))  # a message of the user's own is as it always was
    assert brain.actions.pending is None or brain.actions.pending.allow == "message"


def test_a_group_projects_reminders_still_need_their_yes(friends):
    brain, wa = friends
    for s in ("Start a geography group project with Omar Khalil and Sara, due 20 November", "the jobs are the slides and the script", "give the slides to Sara"):
        assert ask(brain, s).details["local"] == "group_projects", s
    ask(brain, "I paid 40 for dinner with Omar Khalil")
    brain.always_allow._begin(timedelta(0))
    assert "slides" in ask(brain, "remind Sara about the slides").text and brain.actions.awaiting() and not wa.sent and not brain.actions.pending.allow
    ask(brain, "no")
    assert ask(brain, "who owes what?").details["local"] == "group_projects"


def test_without_whatsapp_he_only_writes_it(friends):
    brain, _ = friends
    ask(brain, WHOLE)
    brain.actions.messages = None
    said = ask(brain, "remind Sara to pay me back").text
    assert "for you to send Sara" in said and not brain.actions.awaiting()


def test_the_planners_step(friends):
    brain, wa = friends
    hands = brain.actions
    assert "13.33" in hands.run(Plan(actions=[Action("split_bill", "note", text="I paid 40 dinars for dinner with Omar Khalil and Sara")]))
    assert "Omar Khalil owes you" in hands.run(Plan(actions=[Action("split_bill", "show")]))
    said = hands.run(Plan(actions=[Action("split_bill", "remind", text="Omar, Sara")]))
    assert "2 to write to" in said and hands.awaiting() and not wa.sent
    ask(brain, "cancel")
    assert "Shall I send it?" in hands.run(Plan(actions=[Action("split_bill", "note", text="remind Sara to pay me back")])) and not wa.sent
    ask(brain, "cancel")
    for bad in (Action("split_bill", "note", text="a nice evening"), Action("split_bill", "note")):
        with pytest.raises(ActionError):
            hands._do(bad)
    assert "- split_bill" in planner_prompt("x", user="sir", name="Jarvis", bills=True) and "- split_bill" not in planner_prompt("x", user="sir", name="Jarvis")
    hands.bills = None
    with pytest.raises(ActionError, match="switched off"):
        hands._do(Action("split_bill", "show"))


def test_make_it_six_after_something_else(friends):
    brain, _ = friends
    ask(brain, WHOLE)
    assert ask(brain, "it was 60").details["local"] == "bills" and brain.bills.balances()["Sara"] == {"JOD": 2000}
    ask(brain, "what time is it?")
    for said in ("cancel that", "it was 45"):
        assert (reply := brain.instant(said)) is None or reply.details.get("local") != "bills"
    assert brain.bills.balances()["Sara"] == {"JOD": 2000}


def test_undo_that(friends):
    brain, _ = friends
    ask(brain, WHOLE)
    ask(brain, "Omar paid me back")
    assert "Omar Khalil" not in brain.bills.balances()
    ask(brain, "undo that")
    assert brain.bills.balances()["Omar Khalil"] == {"JOD": 1333}
    ask(brain, "I paid 10 for the taxi with Sara")
    ask(brain, "undo that")
    assert len(brain.bills.kept) == 1


def test_switched_off(tmp_path, monkeypatch):
    from jarvis.bills import make_bills

    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.cfg.raw["bills"] = {"enabled": False}
    assert make_bills(brain.cfg, brain) is None
    brain.bills = None
    assert (reply := brain.instant(DINNER)) is None or reply.details.get("local") != "bills"


@pytest.mark.parametrize("kind", ["bills", "dates"])
def test_a_second_bad_file_does_not_overwrite_the_first_one(tmp_path, kind):
    from jarvis.run_out import RunOut

    store = Bills if kind == "bills" else RunOut
    file = tmp_path / "record.json"
    for partial in ("{first", "{second"):
        file.write_text(partial)
        store(file)
    assert {p.read_text() for p in tmp_path.iterdir()} == {"{first", "{second"}


def test_a_bill_with_a_damaged_id_does_not_stop_new_entries(tmp_path):
    b = made(DINNER)
    path = tmp_path / "bills.json"
    path.write_text(json.dumps({"kept": {"bad": last(b)}}))
    restored = made(file=path)
    assert restored.handle("I paid 30 for lunch with Neri")
    assert owes(restored)["Neri"] == 15
