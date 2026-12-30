"""Claude projects by voice: understanding, asking, sending and hearing back."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from jarvis import claude_backend, projects as mod
from jarvis.actions import ActionError, ActionRunner, planner_prompt
from jarvis.brain import Brain
from jarvis.claude_backend import ClaudeCode, ClaudeError
from jarvis.config import load_config
from jarvis.projects import NOT_YET, Project, Projects, make_projects

FAKE = Path(__file__).with_name("fake_claude.py")


class FakeClaude:
    def __init__(self, answers=("All good.",)):
        self.answers, self.asked, self.sent, self.fail = list(answers), [], [], None
        self.meters = {}

    def read_usage(self):
        return []

    def ask_session(self, session, prompt, *, model):
        if self.fail:
            raise self.fail
        self.asked.append((session, prompt))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def send_to_session(self, session, message):
        if self.fail:
            raise self.fail
        self.sent.append((session, message))


def make(claude=None, **kw):
    return Projects([Project("Jarvis", "session_1"), Project("Shop App", "session_2")], claude or FakeClaude(), **kw)


@pytest.mark.parametrize("said,target,text", [
    ("Tell the Jarvis project to add a mute button.", "Jarvis", "Add a mute button"),
    ("Hey Jarvis, tell the Jarvis project that the HUD is broken", "Jarvis", "The HUD is broken"),
    ("Could you ask my shop app project to use blue, please?", "Shop App", "Use blue"),
    ("Tell project Jarvis to stop", "Jarvis", "Stop"),
    ("Let the ShopApp project know that Sam said yes", "Shop App", "Sam said yes"),
    ("Send a message to the Jervis project: well done", "Jarvis", "Well done"),
    ("Could you start a new thread that adds a mute button to Jarvis?", "Jarvis", "Start a new thread that adds a mute button to Jarvis"),
    ("Start a thread in the Shop App project to fix the login", "Shop App", "Start a thread in the Shop App project to fix the login"),
    ("I want you to open another thread for the shop app website", "Shop App", "Open another thread for the shop app website"),
    ("Can you add a mute button to Jarvis?", "Jarvis", "Add a mute button to Jarvis"),
    ("Add a contact form to the Shop App project", "Shop App", "Add a contact form to the Shop App project"),
    ("Give yourself a mute button", "Jarvis", "Give yourself a mute button"),
])
def test_understands_messages(said, target, text):
    a = make().understand(said)
    assert (a.tool, a.target, a.text) == ("project_send", target, text)


@pytest.mark.parametrize("said,target", [
    ("How's the Jarvis project going?", "Jarvis"),
    ("Jarvis, how is my Shop App project doing", "Shop App"),
    ("What's waiting on me in the Jarvis project?", "Jarvis"),
    ("What's the latest on the shop app project", "Shop App"),
    ("Check on the Jarvis project", "Jarvis"),
    ("How's project Jarvis?", "Jarvis"),
    ("Ask the Jarvis project whether the tests passed", "Jarvis"),
    ("Has the Jarvis project finished the HUD?", "Jarvis"),
    ("Any updates on my projects?", "all"),
    ("How are my Claude projects going", "all"),
    ("What projects do I have?", "list"),
])
def test_understands_questions(said, target):
    a = make().understand(said)
    assert (a.tool, a.target) == ("project_ask", target)


@pytest.mark.parametrize("said", [
    "Open the Jarvis project folder", "How's my physics project going?", "Tell Sam to call me", "What's the weather?",
    "Tell them I'm late", "Any reply?", "Start a new thread about dark mode", "Add milk to my shopping list", "Fix the typo in this email",
    "Create a meeting with Sam on Monday", "Write an email about the Jarvis project", "What is a science project?",
])
def test_leaves_other_requests_alone(said):
    assert make().understand(said) is None


def test_follow_up_goes_to_the_last_project_for_a_while(monkeypatch):
    p = make()
    p.ask("shop app")
    assert p.understand("Tell them to use blue").target == "Shop App"
    assert p.understand("Any reply yet?").target == "Shop App"
    now = mod.time.time()
    monkeypatch.setattr(mod.time, "time", lambda: now + mod.FOLLOW_UP_SECONDS + 1)
    assert p.understand("Tell them to use blue") is None


def test_asking_all_carries_on_past_a_failure():
    claude = FakeClaude()
    p = make(claude)
    assert p.ask("all") == "Jarvis: All good. Shop App: All good."
    claude.fail = ClaudeError("Session not found: session_1")
    assert "can't find the Jarvis project" in p.ask("all")
    with pytest.raises(ActionError, match="don't have a project called physics"):
        p.ask("physics")


@pytest.mark.parametrize("error,said", [
    (ClaudeError("x", "login"), "signed out"), (ClaudeError("x", "limit"), "usage limit"),
    (ClaudeError("Run claude --teleport session_1 from a checkout of a/b."), "single thread"),
])
def test_errors_are_spoken_plainly(error, said):
    claude = FakeClaude()
    claude.fail = error
    with pytest.raises(ActionError, match=said):
        make(claude).ask("Jarvis")


def test_a_message_that_may_have_arrived_is_not_called_lost():
    claude = FakeClaude()
    claude.fail = ClaudeError("Sending took longer than 60 seconds. It may still have arrived.", "timeout")
    with pytest.raises(ActionError, match="may have arrived"):
        make(claude).send("Jarvis", "Add a button")


def test_reply_is_announced_once_it_comes(monkeypatch):
    monkeypatch.setattr(mod, "CHECKS", (0, 0, 0))
    p, said, done = make(FakeClaude([NOT_YET, "The button is in."])), [], threading.Event()
    p.announce = lambda text: (said.append(text), done.set())
    assert "I'll tell you" in p.send("Jarvis", "Add a button")
    assert done.wait(5)
    assert said == ["The Jarvis project has answered. The button is in."]


def test_asking_yourself_ends_the_wait(monkeypatch):
    monkeypatch.setattr(mod, "CHECKS", (30,))
    p = make()
    p.announce = lambda text: None
    p.send("Jarvis", "Add a button")
    stop = p._watching["Jarvis"]
    p.ask("Jarvis")
    assert stop.is_set()


def ago(hours):
    """How Claude ends an answer: the time of the newest message in the conversation."""
    return time.strftime("\nLATEST: %Y-%m-%dT%H:%MZ", time.gmtime(time.time() - hours * 3600 - 30))


@pytest.mark.parametrize("hours,said", [(4, "4 hours ago"), (30, "a day ago"), (24 * 6, "6 days ago")])
def test_old_news_is_said_to_be_old(hours, said):
    p = make(FakeClaude(["All good." + ago(hours)]))
    first = p.ask("Jarvis")
    assert first.startswith(f"All good. The newest message there is from {said}.") and "link" in first
    assert p.ask("Jarvis") == f"All good. The newest message there is from {said}."  # the link is explained once


@pytest.mark.parametrize("end", [
    pytest.param(0, id="now"), pytest.param(1, id="one-hour-ago"), pytest.param(-5, id="five-hours-ahead"),
    "\nLATEST: unknown", "\n\n**LATEST:** soon", "",
])
def test_recent_or_undated_news_is_just_told(end):
    # Workers can collect on opposite sides of a minute. Date the news when it is read.
    if isinstance(end, int):
        end = ago(end)
    assert make(FakeClaude(["All good." + end])).ask("Jarvis") == "All good."


def test_a_time_without_an_answer_is_a_failure():
    with pytest.raises(ActionError, match="couldn't reach"):
        make(FakeClaude([ago(0)])).ask("Jarvis")


def wait_for_reply(monkeypatch, answers):
    monkeypatch.setattr(mod, "CHECKS", (0, 0))
    p, said, done = make(FakeClaude(answers)), [], threading.Event()
    p.announce = lambda text: (said.append(text), done.set())
    p.send("Jarvis", "Add a button")
    assert done.wait(5)
    return said


def test_no_answer_in_a_quiet_conversation_puts_the_link_in_doubt(monkeypatch):
    said, = wait_for_reply(monkeypatch, [NOT_YET + ago(10)])
    assert "hasn't answered" in said and "10 hours ago" in said and "link may be out of date" in said


def test_no_answer_in_a_busy_conversation_does_not_blame_the_link(monkeypatch):
    said, = wait_for_reply(monkeypatch, [NOT_YET + ago(-1)])
    assert "hasn't answered" in said and "link" not in said


def test_an_answer_is_announced_without_its_time(monkeypatch):
    assert wait_for_reply(monkeypatch, ["It's in." + ago(10)]) == ["The Jarvis project has answered. It's in."]


def test_not_being_able_to_look_is_said_and_does_not_blame_the_link(monkeypatch):
    monkeypatch.setattr(FakeClaude, "ask_session", lambda self, *a, **k: (_ for _ in ()).throw(ClaudeError("x", "limit")))
    said, = wait_for_reply(monkeypatch, [NOT_YET])
    assert "couldn't check" in said and "usage limit" in said and "link" not in said


# --- through Jarvis ------------------------------------------------------------
@pytest.fixture
def brain():
    cfg = load_config()
    cfg.raw["projects"] = {"links": {"Jarvis": "https://claude.ai/code/session_1?from=cli", "Bad": "https://claude.ai/code/project/chan_1"}}
    cfg.routes["pc"].prefer = "chatgpt"  # `ask` below is the one that plans
    planned = []

    def ask(prompt, **kw):
        planned.append(prompt)
        return json.dumps({"say": "", "actions": [{"tool": "project_send", "target": "Jarvis", "text": "Add a red mute button",
                                                   "to": "", "subject": "", "count": 0}]})
    claude = FakeClaude()
    b = Brain(cfg, ask=ask, claude=claude, actions=ActionRunner(None, None, settle_seconds=0))
    b.planned, b.fake = planned, claude
    yield b


def say(brain, text):
    return (brain.instant(text) or brain.answer(text)).text


def test_only_session_links_are_used(brain):
    assert brain.projects.names == ["Jarvis"]
    assert make_projects(brain.cfg, None) is None


def test_message_waits_for_a_yes_and_needs_no_planning(brain):
    assert say(brain, "Tell the Jarvis project to add a mute button") == \
        "To the Jarvis project: Add a mute button. Shall I send it?"
    assert not brain.fake.sent
    assert "Sent to the Jarvis project" in say(brain, "Yes")
    session, message = brain.fake.sent[0]
    assert session == "session_1" and message.startswith("Add a mute button\n")
    assert not brain.planned


def test_a_new_thread_is_started_in_the_project(brain):
    assert say(brain, "Could you start a new thread that adds a mute button to Jarvis?") == \
        "To the Jarvis project: Start a new thread that adds a mute button to Jarvis. Shall I send it?"
    say(brain, "Yes")
    assert brain.fake.sent[0][1].startswith("Start a new thread that adds a mute button to Jarvis\n")
    assert not brain.planned


def test_the_only_project_needn_t_be_named(brain):
    assert say(brain, "Start a new thread for dark mode").startswith("To the Jarvis project: Start a new thread for dark mode.")


def test_other_words_about_a_project_go_to_the_planner(brain):
    assert brain.route("I think the Jarvis project needs a mute button").route == brain.actions_route
    assert "Claude projects (Jarvis)" in brain.cfg.routes[brain.actions_route].description
    prompt = brain.build_prompt("hello")
    assert "message their Claude projects (Jarvis)" in prompt and "never say you can't" in prompt


def test_a_waiting_message_is_not_mistaken_for_an_email(brain):
    brain.actions.last_draft = "To: sam"
    say(brain, "Tell the Jarvis project to add a mute button")
    prompt = brain.build_prompt("What are you waiting for?")
    assert "saying: Add a mute button" in prompt and "To: sam" not in prompt


def test_no_sends_nothing(brain):
    say(brain, "Tell the Jarvis project to add a mute button")
    say(brain, "No, leave it")
    assert not brain.fake.sent


def test_a_change_is_planned_again_and_asked_again(brain):
    say(brain, "Tell the Jarvis project to add a mute button")
    assert say(brain, "Yes, but make it red") == "To the Jarvis project: Add a red mute button. Shall I send it?"
    assert "Add a mute button" in brain.planned[0] and "Claude projects: Jarvis" in brain.planned[0]
    assert not brain.fake.sent


def test_planner_only_knows_projects_when_there_are_some():
    assert "project_send" not in planner_prompt("x", user="sir", name="Jarvis")


# --- links kept up to date in the repository ----------------------------------------
def git(where, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(where), *args], check=True, capture_output=True)


@pytest.fixture
def published(tmp_path):
    """A copy of Jarvis from a repository, and a way to publish a project's new link there."""
    origin, copy = tmp_path / "origin", tmp_path / "copy"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")

    def publish(text):
        (origin / mod.LINKS_FILE).write_text(text)
        git(origin, "add", "-A")
        git(origin, "commit", "-qm", "link")
    publish("Jarvis: https://claude.ai/code/session_1")
    git(tmp_path, "clone", "-q", str(origin), str(copy))
    cfg = load_config()
    cfg.raw["projects"] = {"links": {"Jarvis": "auto", "Shop App": "session_2"}}
    claude = FakeClaude()
    p = make_projects(cfg, claude, root=copy)
    p.publish, p.fake, p.copy, p.origin = publish, claude, copy, origin
    return p


def test_an_auto_link_follows_the_repository_without_touching_the_copy(published, monkeypatch):
    p = published
    p.ask("Jarvis")
    p.publish("Jarvis: https://claude.ai/code/session_new")
    now = mod.time.time()
    monkeypatch.setattr(mod.time, "time", lambda: now + mod.LINKS_SECONDS + 1)
    p.ask("Jarvis")
    p.send("Jarvis", "hello")
    assert [s for s, _ in p.fake.asked] == ["session_1", "session_new"] and p.fake.sent[0][0] == "session_new"
    assert "session_1" in (p.copy / mod.LINKS_FILE).read_text()
    tracked = subprocess.run(["git", "-C", str(p.copy), "log", "--oneline", "origin/main"], capture_output=True, text=True).stdout
    assert len(tracked.splitlines()) == 1  # "is there an update?" looks for itself


def test_a_link_given_in_the_settings_is_used_as_it_is(published):
    published.publish("Shop App: session_other")
    published.ask("Shop App")
    assert published.fake.asked[0][0] == "session_2"


def test_offline_the_last_known_link_is_used(published):
    published.origin.rename(published.origin.with_name("gone"))
    published.ask("Jarvis")
    assert published.fake.asked[0][0] == "session_1"


@pytest.mark.parametrize("text", ["{}", "Jarvis: nonsense", "- a list", "Jarvis: [", ""])
def test_no_published_link_is_said(published, text):
    published.publish(text)
    with pytest.raises(ActionError, match="don't have a link to the Jarvis project"):
        published.ask("Jarvis")


def test_an_auto_link_is_fixed_by_claude_and_not_in_the_settings(published):
    published.fake.fail = ClaudeError("Session is archived")
    with pytest.raises(ActionError, match="Ask Claude in that project to update my link"):
        published.ask("Jarvis")
    with pytest.raises(ActionError, match="put it in my settings"):
        published.ask("Shop App")


@pytest.mark.parametrize("links, names", [({"Jarvis": "auto"}, ["Jarvis", "ShopApp"]), ({"Jarvis": "auto", "shopapp": "session_9"}, ["Jarvis", "shopapp"]),
                                          ({"Jarvis": "session_1"}, ["Jarvis"]), ({}, None)])
def test_the_other_projects_in_that_file_are_linked_with_an_auto_link(tmp_path, links, names):
    (tmp_path / mod.LINKS_FILE).write_text("Jarvis: session_1\nShopApp: session_2\nBroken: nonsense\n")
    cfg = load_config()
    cfg.raw["projects"] = {"links": links}
    p = make_projects(cfg, FakeClaude(), root=tmp_path)
    assert (p.names if p else None) == names


# --- Claude Code itself ----------------------------------------------------------
@pytest.fixture
def code(tmp_path, monkeypatch):
    real, started = claude_backend._Process, []

    def start(args, cwd):
        started.append(args)
        return real([sys.executable, str(FAKE), *args[1:]], cwd)
    monkeypatch.setattr(claude_backend, "find_claude", lambda command: "claude")
    monkeypatch.setattr(claude_backend, "_Process", start)
    c = ClaudeCode(workdir=tmp_path, timeout=20)
    c.started = started
    yield c
    c.close()


def test_session_is_read_without_tools(code):
    assert code.ask_session("session_1", "how is it going") == "Good evening."
    args = code.started[0]
    assert args[args.index("--teleport") + 1] == "session_1"
    assert args[args.index("--tools") + 1] == "" and "--allowedTools" not in args and "--no-session-persistence" in args


def test_an_empty_answer_is_asked_again(code, monkeypatch):
    answers = [{"result": ""}, {"result": None}, {"result": "Nearly done."}]
    monkeypatch.setattr(code, "_collect", lambda *a, **k: answers.pop(0))
    assert code.ask_session("session_1", "how is it going") == "Nearly done."
    answers[:] = [{"result": ""}] * 3
    with pytest.raises(ClaudeError, match="no answer"):
        code.ask_session("session_1", "how is it going")


def test_message_is_sent_or_the_reason_given(code):
    code.send_to_session("session_1", "hello\nthere")
    with pytest.raises(ClaudeError, match="Session not found"):
        code.send_to_session("session_missing", "hello")


@pytest.mark.parametrize("said, yes", [("Can you access the Jarvis project?", True), ("Tell the Jarvis project that email doesn't work", True), ("How are my Claude projects going?", True),
                                       ("How is my history project going?", False), ("Open my projects folder", False)])
def test_with_nothing_linked_he_says_so_and_never_yes(said, yes):
    from jarvis.projects import unlinked

    assert unlinked(said) is yes


# ---------- the link is still the old one ----------
@pytest.fixture
def moved(published, tmp_path, monkeypatch):
    """The Jarvis project has a new conversation, and its link isn't published yet."""
    p, now = published, [mod.time.time()]
    monkeypatch.setattr(mod.time, "time", lambda: now[0])
    monkeypatch.setattr(mod, "HELD_LOOKS", (3600,))  # the tests look themselves
    p.file, real = tmp_path / "messages.json", p.fake.send_to_session

    def send(session, message):
        if session == "session_1":
            raise ClaudeError("Session not found: session_1")
        real(session, message)
    p.fake.send_to_session = send
    p.later = lambda seconds: now.__setitem__(0, now[0] + seconds)
    return p


def test_a_message_is_kept_until_the_new_link_is_in(moved):
    with pytest.raises(ActionError, match="kept your message"):
        moved.send("Jarvis", "I updated you")
    moved.later(120)
    assert moved.send_held() == [] and not moved.fake.sent
    again = Projects(moved.projects, moved.fake, published=moved.published, file=moved.file, report_back=False)  # he was closed meanwhile
    moved.publish("Jarvis: https://claude.ai/code/session_new")
    moved.later(120)
    said = again.send_held()
    assert len(said) == 1 and "new link is in" in said[0] and "Sent to the Jarvis project" in said[0]
    assert [(s, m.split("\n")[0]) for s, m in moved.fake.sent] == [("session_new", "I updated you")]
    assert again.send_held() == [] and json.loads(moved.file.read_text()) == []  # and once only


def test_a_message_can_be_called_off_while_it_waits(moved):
    assert moved.call_off("don't send that message") is None
    with pytest.raises(ActionError):
        moved.send("Jarvis", "I updated you")
    assert moved.call_off("Don't send it to Omar") is None
    assert "won't send it to the Jarvis project" in moved.call_off("Actually, don't send that message to the Jarvis project".removeprefix("Actually, "))
    moved.publish("Jarvis: https://claude.ai/code/session_new")
    moved.later(120)
    assert moved.send_held() == [] and not moved.fake.sent


def test_after_a_day_without_a_new_link_he_says_it_never_went(moved):
    with pytest.raises(ActionError):
        moved.send("Jarvis", "I updated you")
    moved.later(mod.HELD_FOR + 1)
    said = moved.send_held()
    assert "wasn't sent: I updated you" in said[0] and moved.send_held() == []


def test_signed_out_or_offline_keeps_nothing(moved):
    def send(session, message):
        raise ClaudeError("Not found: no such host", "timeout")
    moved.fake.send_to_session = send
    with pytest.raises(ActionError, match="too long"):
        moved.send("Jarvis", "I updated you")
    assert not moved._held


def test_he_says_so_while_a_message_is_on_its_way(monkeypatch):
    monkeypatch.setattr(mod, "SOON", 0.05)
    claude, order = FakeClaude(), []
    claude.send_to_session = lambda session, message: (time.sleep(0.2), order.append("sent"))
    p = make(claude, report_back=False)
    p.meanwhile = lambda: order.append("going ahead")
    assert p.send("Jarvis", "hello") == "Sent to the Jarvis project." and order == ["going ahead", "sent"]
    claude.send_to_session = lambda session, message: order.append("sent")  # there at once: nothing to say
    p.send("Jarvis", "hello")
    assert order == ["going ahead", "sent", "sent"]


def test_a_message_that_fails_meanwhile_is_not_called_sent(monkeypatch):
    monkeypatch.setattr(mod, "SOON", 0.01)
    claude = FakeClaude()

    def fails(session, message):
        time.sleep(0.05)
        raise ClaudeError("Session not found")
    claude.send_to_session = fails
    p = make(claude)
    p.meanwhile = lambda: 1 / 0  # nor does a voice that breaks stop it
    with pytest.raises(ActionError):
        p.send("Jarvis", "hello")
