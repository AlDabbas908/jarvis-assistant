"""WhatsApp heads-ups (alerts.py): who is picked, what is said and when, and replying."""
import json
import subprocess
import threading
import time
import types
from datetime import datetime

import pytest
from test_actions import runner
from test_chats import SECRET, Speaker, msg, reader
from test_convlog import lines
from test_messages import CHROME, browser, chat, site  # noqa: F401
from test_voice_loop import ANSWER, talk

from jarvis import main as jmain
from jarvis import own_chrome
from jarvis.actions.runner import Action, Plan, planner_prompt
from jarvis.alerts import Alerts, asked
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.conversation import hidden, shown
from jarvis.conversation import shown
from jarvis.convlog import ConversationLog
from jarvis.hud import Hud
from jarvis.mail_alerts import MailAlerts
from jarvis.own_chrome import ChromeError, OwnChrome


# ---------- understanding ----------
@pytest.mark.parametrize("said,who,kind", [
    ("Tell me when Abbas messages me", "Abbas", "on"), ("Hey Jarvis, let me know if Abbas texts me on WhatsApp", "Abbas", "on"), ("tell me whenever Abbas and Omar message me", "Abbas and Omar", "on"),
    ("let me know when I get a message from Abbas", "Abbas", "on"), ("tell me when Abbas sends me a WhatsApp", "Abbas", "on"), ("notify me about messages from Abbas", "Abbas", "on"),
    ("tell me when the padel boys group messages", "padel boys", "on"), ("tell me when anyone messages me on WhatsApp", "anyone", "on"), ("turn on WhatsApp notifications for Abbas", "Abbas", "on"),
    ("tell me when Abbas replies", "Abbas", "once"), ("let me know as soon as he answers", "Omar", "once"), ("tell me if Abbas gets back to me", "Abbas", "once"),
    ("stop telling me when Abbas messages me", "Abbas", "off"), ("don't tell me about messages from Abbas any more", "Abbas", "off"), ("stop the WhatsApp heads-ups", "", "off"),
    ("turn off WhatsApp notifications for Abbas", "Abbas", "off"), ("take Abbas off my WhatsApp heads-ups", "Abbas", "off"),
    ("who are you watching for on WhatsApp?", "", "list"), ("what WhatsApp heads-ups do I have?", "", "list"), ("whose messages do you tell me about?", "", "list"),
])
def test_asking(said, who, kind):
    a = asked(said, lately="Omar")
    assert (a.tool, a.target, a.text) == ("whatsapp_alerts", who, kind)


@pytest.mark.parametrize("said", [
    "tell me when it's six", "tell me when the download finishes", "tell me when Ms Dina emails me", "tell me when Abbas messages me on Discord", "tell me about Abbas", "warn me 20 minutes before my meetings",
    "what did Abbas say?", "tell me when the project replies", "stop the homework heads-ups", "any new WhatsApps?", "tell me if you answer", "message Abbas on WhatsApp that padel is at six", "turn off notifications"])
def test_not_asking(said):
    assert asked(said) is None


# ---------- picking ----------
def picker(tmp_path, *chats, known="", **more):
    r, app = reader(tmp_path, *chats, known=known, **more)
    now = [1000.0]
    a = r.messages.chats.alerts = Alerts(r.messages.chats, tmp_path / "w.json", clock=lambda: now[0])
    a.now = now
    a.taught = 9
    return r, app, a


def want(r, who, kind="on"):
    return shown(r.run(Plan(say="Done!", actions=[Action("whatsapp_alerts", who, text=kind)])))


def test_picking_and_dropping_people(tmp_path):
    r, app, a = picker(tmp_path, chat("Abbas Hourani 🎾", "Hi"), chat("Omar", "Yo"), chat("Padel boys", "x", group=True))
    assert want(r, "", "list").startswith("Nobody yet") and not a.on
    assert want(r, "Abbas and Omar") == "I'll tell you whenever Abbas Hourani 🎾 and Omar message you on WhatsApp." and not app.opened
    assert want(r, "Padel boys", "once") == "I'll tell you when Padel boys replies."
    again = Alerts(r.messages.chats, tmp_path / "w.json")
    assert [(p["name"], p["once"]) for p in again.people] == [("Abbas Hourani 🎾", False), ("Omar", False), ("Padel boys", True)]
    assert want(r, "", "list") == "I tell you when Abbas Hourani 🎾 and Omar message you on WhatsApp. I'm also waiting for a reply from Padel boys."
    assert want(r, "Abbas", "off") == "I won't tell you about Abbas Hourani 🎾 any more." and "wasn't telling" in want(r, "Zed", "off")
    assert "can't find Zed" in want(r, "Zed")
    assert want(r, "", "off") == "No more WhatsApp heads-ups." and not a.on


def test_which_one_then_the_rest(tmp_path):
    r, _, a = picker(tmp_path, chat("Sara Work", "Hi"), chat("Sara Khoury", "Yo"), chat("Omar", "Yo"))
    assert want(r, "Sara and Omar").startswith("Which Sara: ")
    assert r.answer_pending("the work one") == "I'll tell you whenever Sara Work and Omar message you on WhatsApp."
    assert [p["name"] for p in a.people] == ["Sara Work", "Omar"]


def test_someone_in_the_contacts_needs_no_look(tmp_path):
    r, app, a = picker(tmp_path, linked=False, known='- Abbas Hourani: whatsapp "Abbas"\n')
    assert want(r, "Abbas") == "I'll tell you whenever Abbas messages you on WhatsApp."
    a.look([chat("Abbas", "Old", 0)])
    assert a.people[0]["id"] == "Abbas@lid"


# ---------- noticing ----------
def after(a, seconds=5):
    a.now[0] += seconds
    a.sum_up()
    w = a.due()
    return w and shown(a.words(w))


def test_only_new_ones_from_those_picked(tmp_path):
    r, _, a = picker(tmp_path, chat("Abbas", "Old one", 2))
    want(r, "Abbas")
    a.look([chat("Abbas", "Old one", 2), chat("Omar", "Hi", 1)])
    assert after(a) is None  # there before he started
    a.look([chat("Omar", "You there?", 2), chat("Abbas", "Padel at 6?", 3)])
    assert a.due() is None  # another may be on its way
    assert after(a) == "Abbas on WhatsApp: Padel at 6?" and after(a) is None
    a.look([chat("Abbas", "One", 4)]); a.look([chat("Abbas", "Two.", 5)])
    assert after(a) == "Abbas sent 2 on WhatsApp: One. Two."
    a.look([chat("Abbas", "Last", 9)])
    assert after(a) == "Abbas sent 4 on WhatsApp, the last one: Last."
    a.look([chat("Abbas", "Reacted 👍 to: \"ok\"", 9)])
    assert after(a) is None


def test_read_on_the_phone_or_answered_is_not_said(tmp_path):
    r, _, a = picker(tmp_path, chat("Abbas"))
    want(r, "Abbas")
    a.look([chat("Abbas")])
    a.look([chat("Abbas", "Hi", 1)]); a.look([chat("Abbas", "Hi", 0)])
    assert after(a) is None
    a.look([chat("Abbas", "Hi again", 1)]); a.look([chat("Abbas", "Yo", 0, mine=True)])
    assert after(a) is None


def test_it_waits_while_he_is_busy_and_after_a_game(tmp_path):
    r, _, a = picker(tmp_path, chat("Abbas"))
    want(r, "Abbas")
    a.look([chat("Abbas", "Before", 1)])
    a.quiet = lambda: True
    a.look([chat("Abbas", "Hi", 2)])
    assert after(a, 900) is None
    a.quiet = lambda: False
    a._live = False  # a game: Chrome is closed, so it isn't known if that was read since
    assert after(a) is None
    a.look([chat("Abbas", "Read those, then this", 2)])
    assert after(a) == "Abbas sent 2 on WhatsApp: Hi. Read those, then this."


def test_once_anyone_and_groups(tmp_path):
    r, _, a = picker(tmp_path, chat("Abbas"), chat("Padel boys", group=True))
    want(r, "Abbas", "once"); want(r, "Padel boys")
    a.look([])
    a.look([chat("Abbas", "Yes", 1), chat("Padel boys", "I'm in", 1, group=True, who="Omar", muted=True)])
    assert after(a) == "Abbas on WhatsApp: Yes." and after(a) == "Omar in Padel boys on WhatsApp: I'm in."
    a.look([chat("Abbas", "More", 2)])
    assert after(a) is None
    want(r, "anyone")
    a.look([chat("Mum", "Call me", 1), chat("Noise", "x", 1, muted=True), chat("Trip", "x", 1, group=True)])
    assert after(a) == "Mum on WhatsApp: Call me." and after(a) is None


def test_what_he_was_told_another_way_is_not_said_again(tmp_path):
    r, app, a = picker(tmp_path, chat("Abbas", "Hi", 1))
    want(r, "Abbas")
    a.look([chat("Abbas")]); a.look(app.chats)
    r.run(Plan(actions=[Action("whatsapp_read")]))
    assert after(a) is None


# ---------- replying ----------
def told(tmp_path, *names, group=False):
    r, app, a = picker(tmp_path, people=list(names) or ["Abbas"])
    a.people = [{"name": n, "id": "", "once": False} for n in names or ["Abbas"]]
    a.look([])
    a.look([chat(n, "Coming?", 1, group=group) for n in names or ["Abbas"]])
    a.now[0] += 5
    while a.due():
        pass
    return r, app


@pytest.mark.parametrize("said,text", [
    ("Reply that I'm on my way", "I'm on my way"), ("reply I'm on my way", "I'm on my way"), ("tell him I'll be there at six", "I'll be there at six"), ("reply to Abbas saying yes", "Yes"),
    ("text him back that I can't", "I can't"), ("answer him, see you there", "See you there"), ("reply saying are you coming?", "Are you coming?"), ("reply yes on WhatsApp", "Yes")])
def test_reply(tmp_path, said, text):
    r, app = told(tmp_path)
    a = r.messages.chats.asked(said)
    assert (a.tool, a.to, a.text) == ("message", "Abbas", text)
    assert r.run(Plan(actions=[a])) == f'To Abbas on WhatsApp: "{text}" Shall I send it?' and not app.sent
    assert "delivered" in r.answer_pending("yes") and app.sent == [("Abbas", text)]


def test_just_reply_asks_what_to_say(tmp_path):
    r, app = told(tmp_path)
    assert r.run(Plan(actions=[r.messages.chats.asked("reply")])) == "What should I say to Abbas?"
    assert r.answer_pending("Tell him I'm five minutes away.") == 'To Abbas on WhatsApp: "I\'m five minutes away" Shall I send it?'
    r.answer_pending("no")
    r.run(Plan(actions=[r.messages.chats.asked("reply to him")]))
    r.answer_pending("no, never mind")
    assert not app.sent and not r.awaiting()


@pytest.mark.parametrize("said", ["tell him he should bring the ball", "reply about the padel game", "reply to the email from Sara", "tell me a joke", "answer the question", "reply to him and open Spotify"])
def test_not_a_reply_word_for_word(tmp_path, said):
    r, _ = told(tmp_path)
    assert r.messages.chats.asked(said) is None


def test_reply_is_not_for_an_email_or_an_old_message(tmp_path):
    r, _ = told(tmp_path)
    r.emailed_at = time.time() + 1
    assert r.messages.chats.asked("reply that I'm on my way") is None
    r.emailed_at, r.messages.chats.at = 0, time.time() - 1000
    assert r.messages.chats.asked("reply that I'm on my way") is None


def test_two_at_once_are_asked_about_and_groups_refused(tmp_path):
    r, app = told(tmp_path, "Abbas", "Omar")
    assert r.run(Plan(actions=[r.messages.chats.asked("reply that I'm in")])) == "To Abbas or Omar?"
    assert r.answer_pending("Abbas").startswith('To Abbas on WhatsApp: "I\'m in"')
    (tmp_path / "g").mkdir()
    r, app = told(tmp_path / "g", "Padel boys", group=True)
    assert "not to a group" in r.run(Plan(actions=[r.messages.chats.asked("reply that I'm in")])) and not app.sent


def test_a_reply_is_to_whoever_he_spoke_up_about_last(tmp_path):
    r, _ = told(tmp_path)
    r.outlook = types.SimpleNamespace(has_draft=False)
    r.mail_alerts = MailAlerts(r.outlook)
    r._carry_out(Action("email_alerts", "Mr Tamer", text="on"))  # asking for the next heads-up is no email to answer
    assert r.messages.chats.asked("reply that I'm in").to == "Abbas"
    r.mail_alerts._last = ("Tamer Haddad", time.time() + 1)
    assert r.messages.chats.asked("reply that I'm in") is None


# ---------- said, and kept nowhere ----------
def test_it_is_said_and_kept_nowhere(tmp_path, capsys):
    r, app, a = picker(tmp_path, chat("Abbas"))
    log, cfg = ConversationLog(tmp_path / "logs"), load_config()
    brain = Brain(cfg, ask=lambda *x, **k: pytest.fail("no model is needed"), actions=r, claude=None, log=log)
    hud, speaker = Hud(cfg, port=0), Speaker()
    want(r, "Abbas")
    a.look([]); a.look([chat("Abbas", SECRET, 1)])
    a.run = lambda: None
    jmain._watch_messages(brain, speaker, hud.bus, jmain.announcer(brain, speaker, hud.bus))
    a.quiet = lambda: False
    a.now[0] += 5
    w = a.due()
    jmain._offered.clear()
    a.say(a.words(w), "Abbas wrote")
    assert SECRET in speaker.said[-1] and jmain._offered.is_set()
    jmain._offered.clear()
    everywhere = json.dumps(lines(tmp_path / "logs")) + str(list(brain.history)) + capsys.readouterr().out + (tmp_path / "w.json").read_text()
    assert "4471" not in everywhere and "left out of the log" in everywhere
    assert "4471" in brain.history.last()


def test_quiet_times(tmp_path, monkeypatch):
    r, _, a = picker(tmp_path, chat("Abbas"))
    brain = Brain(load_config(), ask=lambda *x, **k: None, actions=r, claude=None)
    a.run = lambda: None
    bus = types.SimpleNamespace(state="standby", muted={"voice": False, "mic": False})
    jmain._watch_messages(brain, Speaker(), bus, lambda *x, **k: None)
    monkeypatch.setattr(jmain, "_last_request", [time.time()])
    assert not a.quiet()
    bus.state = "listening"
    assert a.quiet()
    bus.state, bus.muted["voice"] = "standby", True
    assert a.quiet()
    bus.muted["voice"] = False
    r._ask("Close Chrome?", lambda: "")
    assert a.quiet()


def test_the_planner_knows():
    assert "- whatsapp_alerts:" in planner_prompt("x", user="sir", name="Jarvis", messages=True, chats=True)
    assert "- whatsapp_alerts:" not in planner_prompt("x", user="sir", name="Jarvis", messages=True)


# ---------- the voice loop ----------
def test_a_reply_needs_no_wake_word_and_other_talk_is_left_alone(monkeypatch, tmp_path):
    r, _ = told(tmp_path)
    for heard, expected in ((["so what are we having for dinner"], []), (["reply that I'm in"], ['To Abbas on WhatsApp: "I\'m in" Shall I send it?'])):
        jmain._offered.set()
        said, waits, brain = talk(monkeypatch, heard, actions=r)
        assert [s for s in said if s.startswith("To ")] == expected and ANSWER not in said


def test_read_it_needs_no_wake_word_after_an_email(monkeypatch, tmp_path):
    r = runner()
    read, r.outlook = [], types.SimpleNamespace(read=lambda who: read.append(who) or "It says hello.", has_draft=False)
    r.mail_alerts = MailAlerts(r.outlook)
    for told, heard, expected in ((True, "read it", ["Tamer Haddad"]), (True, "so what are we having for dinner", []), (False, "read it", [])):
        r.mail_alerts._last, read[:] = ("Tamer Haddad" if told else "", time.time()), []
        jmain._offered.set()
        said, _, _ = talk(monkeypatch, [heard], actions=r)
        assert read == expected and ANSWER not in said


# ---------- watching ----------
class Watched:
    """A WhatsApp whose list is watched: each watch() shows the next lists."""
    def __init__(self, *turns):
        self.turns, self.seen = list(turns), threading.Event()

    def watch(self, tell, stop):
        turn = self.turns.pop(0) if self.turns else []
        if isinstance(turn, Exception):
            raise turn
        for rows in turn:
            tell(rows)
        self.seen.set()
        while not stop():
            time.sleep(0.01)


def test_running(tmp_path):
    r, _, a = picker(tmp_path, chat("Abbas"))
    said, spoken = [], threading.Event()
    a.chats.whatsapp = Watched([[chat("Abbas")], [chat("Abbas", "Hi", 1)]])

    def say(text, why):
        said.append(shown(text))
        spoken.set()

    a.say = say
    a.people = [{"name": "Abbas", "id": "", "once": False}]
    a.run()
    try:
        assert a.chats.whatsapp.seen.wait(5)
        a.now[0] += 3
        assert a.due() is None and not said
        a.now[0] += 1
        assert spoken.wait(5)
    finally:
        a.close()
    assert said == ["Abbas on WhatsApp: Hi."] and not a._threads[0].is_alive()


def test_a_background_page_lets_others_go_first(tmp_path, monkeypatch):
    c, order = OwnChrome(tmp_path, chrome="none"), []

    def background():
        with c._turn(patient=True):
            order.append("in")
            while not c.wanted:
                time.sleep(0.01)
        order.append("out")
    t = threading.Thread(target=background); t.start()
    while not order:
        time.sleep(0.01)
    with c._turn():
        order.append("asked")
    t.join(5)
    assert order[0] == "in" and set(order) == {"in", "out", "asked"} and not c.wanted
    c._window = types.SimpleNamespace(poll=lambda: None, pid=1)
    monkeypatch.setattr("jarvis.own_chrome._no_windows", lambda process: False)
    pytest.importorskip("websocket")
    with pytest.raises(ChromeError), c.page(patient=True):
        pass
    assert c._window  # a sign-in window is left alone


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_watching_in_a_real_browser(tmp_path, site):  # noqa: F811
    w, got = browser(tmp_path, f"{site[0]}/arriving"), []
    w.watch(got.append, lambda: len(got) > 1)
    first, then = ({r["name"]: (r["unread"], r["last"], r["at"]) for r in rows} for rows in got[:2])
    assert first["Omar"] == (0, "5", "Yesterday") and then["Omar"] == (1, "Just now", "5:50 PM")


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_one_left_behind_is_ended(tmp_path, site, monkeypatch):  # noqa: F811
    running = own_chrome._main_processes
    monkeypatch.setattr(own_chrome, "_main_processes", lambda image: running(image) or running("chrome"))  # where it's started by a script
    w = browser(tmp_path, f"{site[0]}/news")
    left = w.chrome._start("--headless=new", "--remote-debugging-port=0", "--mute-audio", "about:blank")
    w.chrome._target(left, w.chrome.folder / "DevToolsActivePort")
    assert left.poll() is None
    assert len(w.unread()) == 4
    assert left.wait(5) is not None


# ---------- summed up ----------
LONG = "Bro the physics teacher moved the lab to Thursday so bring your goggles and the blue folder"


def summing(tmp_path, *chats):
    r, _, a = picker(tmp_path, *chats)
    prompts = []
    r.messages.chats.voices.ask = lambda prompt, schema: prompts.append(prompt) or '{"gists": ["Abbas says the lab is on Thursday."]}'
    return r, a, prompts


def test_a_heads_up_is_summed_up(tmp_path):
    r, a, prompts = summing(tmp_path, chat("Abbas", "Old"), chat("Boys", "Old", group=True), chat("Omar", "Old"))
    want(r, "Abbas and Boys")
    a.look([chat("Abbas", "Old"), chat("Boys", "Old", group=True), chat("Omar", "Old")])
    a.look([chat("Abbas", LONG, 1), chat("Omar", LONG, 1)])
    a.now[0] += 5
    a.sum_up()
    said = a.words(a.due())
    assert shown(said) == "On WhatsApp: Abbas says the lab is on Thursday." and "Thursday" not in hidden(said)
    assert len(prompts) == 1 and LONG in prompts[0]  # and nothing of Omar's, who wasn't picked
    a.look([chat("Abbas", LONG, 6)])
    assert after(a) == "Abbas sent 5 on WhatsApp. The last one: Abbas says the lab is on Thursday."
    a.look([chat("Boys", LONG, 2, group=True, who="Zaid")])
    assert after(a) == "2 new in Boys on WhatsApp. The last one: Abbas says the lab is on Thursday."


def test_a_few_words_and_a_bad_moment_ask_no_model(tmp_path):
    r, a, prompts = summing(tmp_path, chat("Abbas", "Old"))
    want(r, "Abbas")
    a.look([chat("Abbas", "Old")])
    a.look([chat("Abbas", "Coming?", 1)])
    assert after(a) == "Abbas on WhatsApp: Coming?" and not prompts
    a.look([chat("Abbas", LONG, 2)])
    a.quiet = lambda: True
    assert after(a) is None and not prompts
    a.quiet = lambda: False
    assert after(a) == "On WhatsApp: Abbas says the lab is on Thursday."


def test_one_that_came_meanwhile_is_not_left_out(tmp_path):
    r, a, _ = summing(tmp_path, chat("Abbas", "Old"))
    want(r, "Abbas")
    a.look([chat("Abbas", "Old")])
    a.look([chat("Abbas", LONG, 1)])
    a.now[0] += 5
    a.sum_up()
    a.look([chat("Abbas", "Actually Friday", 2)])
    a.now[0] += 5
    assert "Actually Friday" in shown(a.words(a.due()))


def test_with_no_summary_the_heads_up_is_read(tmp_path):
    r, a, _ = summing(tmp_path, chat("Abbas", "Old"))
    r.messages.chats.voices.ask = lambda *_: "no JSON"
    want(r, "Abbas")
    a.look([chat("Abbas", "Old")])
    a.look([chat("Abbas", LONG, 1)])
    assert after(a) == f"Abbas on WhatsApp: {LONG}."


def test_a_full_disk_loses_nobody_already_watched_for(tmp_path, monkeypatch):
    from pathlib import Path

    from jarvis.headsup import HeadsUp
    from jarvis.messages import Contacts, Person

    chat, mail, soon, people = tmp_path / "wa.json", tmp_path / "mail.json", tmp_path / "soon.json", tmp_path / "contacts.md"
    a, m, h, c = Alerts(None, chat), MailAlerts(None, mail), HeadsUp(path=soon), Contacts(people)
    a.people, h.said = [{"name": "Sara Haddad", "id": "", "once": False}], {"padel": datetime.now().isoformat()}
    m.people = [{"name": "Mr Tamer", "since": datetime.now()}]
    a._save(), m._save(), h._save(), c.save(Person("Sara Haddad", "962791234567"))

    def full(path, text, **_):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text[:len(text) // 2])
        raise OSError("No space left on device")
    monkeypatch.setattr(Path, "write_text", full)
    a._save(), m._save(), h._save()
    with pytest.raises(OSError):
        c.save(Person("Omar Khalil", "962791234567"))
    assert Alerts(None, chat).people == a.people and MailAlerts(None, mail).people == m.people and HeadsUp(path=soon).said == h.said
    assert [p.name for p in Contacts(people).all()] == ["Sara Haddad"]


def test_something_new_to_wait_for_is_looked_for_at_once_after_whatsapp_failed(tmp_path):
    import threading

    r, app, a = picker(tmp_path, chat("Omar", "Hi"))
    want(r, "Omar")
    looks, twice = [], threading.Event()

    def watch(tell, stop):
        looks.append(1)
        if len(looks) == 2:
            twice.set()
        raise RuntimeError("offline")
    app.watch = watch
    t = threading.Thread(target=a._watch, daemon=True)
    t.start()
    try:
        assert not twice.wait(0.4) and len(looks) == 1
        a._wake.set()
        assert twice.wait(5)
    finally:
        a._stop.set()
        a._wake.set()
        t.join(5)
    assert not t.is_alive()


def slow_page(monkeypatch, w, step):
    """A page of WhatsApp's on which every look takes `step` seconds of a made-up clock."""
    from contextlib import contextmanager

    from jarvis import own_chrome, slow_internet, whatsapp

    clock = [1000.0]
    monkeypatch.setattr(slow_internet.time, "monotonic", lambda: clock[0])
    lists = []

    class Page:
        kept = keep = False

        def eval(self, js):
            if not slow_internet.remaining(30):  # as own_chrome.Page.call
                raise own_chrome.ChromeError(slow_internet.FAILED)
            clock[0] += step
            return {"linked": True} if js == whatsapp.STATE else lists[-1]

    @contextmanager
    def page(**how):
        yield Page()
    w.chrome = types.SimpleNamespace(page=page, wanted=False)
    w._size = w._home = w._leave = lambda page: True
    w._settled = lambda page: lists[-1]
    return clock, lists


def test_the_list_is_watched_for_hours_and_not_for_45_seconds(tmp_path, monkeypatch):
    from jarvis import whatsapp

    w = whatsapp.WhatsApp(None, sleep=lambda s: None)
    clock, lists = slow_page(monkeypatch, w, 2.0)
    lists.append(["old"])
    got = []

    def stop():
        if clock[0] > 4600 and len(lists) == 1:
            lists.append(["old", "new"])
        return len(got) > 1
    w.watch(got.append, stop)
    assert got == [["old"], ["old", "new"]] and clock[0] > 4600


def test_only_what_somebody_waits_for_has_to_be_done_in_45_seconds(tmp_path, monkeypatch):
    from jarvis import slow_internet, whatsapp

    w = whatsapp.WhatsApp(None, sleep=lambda s: None)
    clock, lists = slow_page(monkeypatch, w, 20.0)
    lists.append([])

    def looks(n):
        with w._page() as page:
            return [page.eval(whatsapp.LIST) for _ in range(n)]
    assert len(looks(9)) == 9  # by himself: a long chat, or a big file
    with slow_internet.exchange({}, lambda line: None), pytest.raises(ChromeError, match="too slow"):
        looks(9)


def test_after_a_watch_that_worked_he_looks_again_soon_and_for_somebody_who_writes_always_soon(tmp_path):
    r, app, a = picker(tmp_path, chat("Omar", "Hi"))
    want(r, "Omar")
    waits, works = [], []

    def watch(tell, stop):
        if works:
            tell(app.chats)
        raise ChromeError("offline")

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 7:
            works.append(1)
        elif len(waits) == 9:
            works.clear()
            a.also = [types.SimpleNamespace(waiting=lambda: True, in_game=lambda: True, saw=lambda rows: None)]
        elif len(waits) == 14:
            a._stop.set()
    app.watch, a._wake = watch, types.SimpleNamespace(wait=wait, clear=lambda: None, set=lambda: None)
    a._watch()
    assert waits[:7] == [60, 120, 240, 480, 960, 1800, 1800] and waits[7:9] == [60, 60] and set(waits[9:]) == {30}
