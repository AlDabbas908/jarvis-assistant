"""A Claude project on the display (jarvis/project_room.py): what is understood, what is read, previews, and yeses that count and that don't."""
import json
import threading
import types
import urllib.error
import urllib.request

import pytest

from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.claude_backend import ClaudeError
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.hud.stage import Stage
from jarvis.project_room import Room, clean_page, kept_links, progress, read_copy, read_out
from jarvis.projects import Project, Projects, make_projects

NOW = 1_800_000_000.0
CHAN = "chan_01AbC"
READING = {
    "about": "a voice assistant", "now": "Four threads are working and one waits for you.", "look": "gold on black",
    "threads": [
        {"title": "Fix the login page", "state": "working", "note": "writing tests"},
        {"title": "Pick a colour", "state": "waiting", "asks": "Say gold or blue", "press": False, "note": ""},
        {"title": "Merge the newspaper", "state": "review", "asks": "Merge it", "press": True, "note": "tests pass"},
        {"title": "Fix the login page", "state": "done"}, {"title": "Odd one", "state": "dancing"}],
    "next": ["Test on the Mac", 7, "Film it"],
    "ideas": [{"title": "Rain check", "what": "It looks at the forecast before you leave.", "from": "you"}, {"title": "Morning paper", "what": "A page each morning."}]}
PAGE = "<!doctype html><html><head><title>x</title></head><body>" + "<p>Rain check</p>" * 40 + "</body></html>"


def listed(tid, title, state, at="2027-01-15T07:00:00Z"):
    return {"thread_id": tid, "title": title, "state": state, "last_activity_at": at}


def copy(*threads, at="2027-01-15T07:30:00Z"):
    result = json.dumps({"threads": list(threads)})
    lines = [{"message": {"content": f'<wake current-time="{at}"><project id="{CHAN}" type="project">hello</project></wake>'}},
             {"message": {"content": [{"type": "tool_result", "content": [{"type": "text", "text": result}]}]}}, {"type": "summary"}]
    return "\n".join(map(json.dumps, lines)) + "\nnot json"


COPY = copy(listed("cmsg_1", "Fix the login page", "working"), listed("cmsg_2", "Pick a colour", "blocked"), listed("cmsg_3", "Merge the newspaper", "review_ready"),
            listed("cmsg_4", "Whiteboard", "done"), listed("cmsg_5", "Long ago", "done", "2026-12-01T00:00:00Z"))


class FakeClaude:
    def __init__(self):
        self.asked, self.sent, self.drawn, self.fail, self.said, self.page, self.wait = [], [], [], None, json.dumps(READING), PAGE, None
        self.meters = {}

    def ask_session(self, session, prompt, *, model="sonnet", effort="low", timeout=90, on_copy=None):
        self.asked.append(session)
        if self.wait:
            self.wait.wait(5)
        if self.fail:
            raise self.fail
        if on_copy:
            on_copy(COPY)
        return self.said

    def send_to_session(self, session, message):
        if self.fail:
            raise self.fail
        self.sent.append((session, message))

    def __call__(self, prompt, **kw):
        self.drawn.append((prompt, kw))
        if self.fail:
            raise self.fail
        return json.dumps({"said": "A card with the rain on it.", "page": self.page})


class Clock:
    def __init__(self):
        self.t = NOW

    def __call__(self):
        return self.t


def settle():
    for t in list(threading.enumerate()):
        if t.name.startswith("project-") and t.name not in ("project-reply", "project-link"):  # another test's may still look for links, for as long as it lives
            t.join(5)


@pytest.fixture
def room(tmp_path):
    claude, clock = FakeClaude(), Clock()
    projects = Projects([Project("Jarvis", "session_1"), Project("ShopApp", "session_2")], claude, report_back=False)
    r = Room(projects, claude, folder=tmp_path, now=clock, opener=lambda url: r.opened.append(url))
    r.opened, r.said, r.clock = [], [], clock
    r.stage = Stage(types.SimpleNamespace(publish=lambda *a, **k: None))
    r.announce = lambda text, **how: r.said.append(text)
    return r


@pytest.fixture
def up(room):
    room.handle("Open project Jarvis")
    settle()
    room.said.clear()
    return room


# ---------- reading ----------
def test_a_reading_takes_its_ids_and_times_from_the_conversation_itself():
    shot = read_out(f"Here it is:\n```json\n{json.dumps(READING)}\n```", read_copy(COPY), NOW)
    assert shot["chan"] == CHAN and shot["latest"] == 1799998200
    assert [(t["title"], t["id"], t["state"]) for t in shot["threads"]] == [
        ("Pick a colour", "cmsg_2", "waiting"), ("Merge the newspaper", "cmsg_3", "review"), ("Fix the login page", "cmsg_1", "working"), ("Whiteboard", "cmsg_4", "done")]
    assert shot["next"] == ["Test on the Mac", "Film it"] and [i["own"] for i in shot["ideas"]] == [True, False]
    assert progress(shot["threads"], NOW) == (1, 4)


@pytest.mark.parametrize("said", ["", "I can't do that.", "{}", '{"now": "", "threads": []}', "{broken"])
def test_an_answer_with_no_reading_in_it_is_refused(said):
    with pytest.raises(ValueError):
        read_out(said, {}, NOW)


def test_a_yes_counts_as_needing_his_own_press_unless_it_is_known_not_to():
    shot = read_out(json.dumps({"now": "x", "threads": [{"title": "A", "state": "waiting"}, {"title": "B", "state": "waiting", "press": False}]}), {}, NOW)
    assert [t["press"] for t in shot["threads"]] == [True, False] and shot["latest"] is None and shot["threads"][0]["id"] == ""


def test_a_thread_missing_from_the_list_is_found_by_a_link_or_an_earlier_reading(up):
    said = "\n".join([json.dumps({"message": {"content": "See [Fix the login page](#cmsg_7) and [my draft](#cmsg_8/cmsg_9)."}})])
    shot = read_out(json.dumps(READING), read_copy(said), NOW)
    assert {t["title"]: t["id"] for t in shot["threads"]} == {"Fix the login page": "cmsg_7", "Pick a colour": "", "Merge the newspaper": ""}
    up.claude.ask_session = lambda *a, **k: json.dumps(READING)
    up.handle("refresh")
    settle()
    assert up.stage.card["project"]["threads"][0]["id"] == "cmsg_2"


# ---------- opening ----------
@pytest.mark.parametrize("said", ["Open project Jarvis", "Hey Jarvis, open project Jarvis", "open the Jarvis project", "Bring up my Jarvis project please", "show me the Jarvis project on the screen",
                                  "Pull up project Jarvis"])
def test_the_ways_of_opening_a_project(room, said):
    assert "Give me a minute" in room.handle(said)
    settle()
    card = room.stage.card
    assert card["kind"] == "project" and card["title"] == "Jarvis" and card["private"] and card["project"]["done"] == 1 and not card["reading"]
    assert room.said == ["The Jarvis project is up, sir. Four threads are working and one waits for you."]


@pytest.mark.parametrize("said", ["Open my physics project", "open project proposal", "Open the Jarvis project folder", "open the project plan", "open Spotify", "show me the weather",
                                  "what does this project need", "open the science fair project", "build it", "yes", "tell the Jarvis project to add a clock", "how's the Jarvis project going?"])
def test_what_is_left_to_others(room, said):
    assert room.handle(said) is None and room.action is None and not room.stage.cards


def test_it_opens_at_once_from_what_was_kept_and_then_renews(up, tmp_path):
    again = Room(up.projects, up.claude, folder=tmp_path, now=up.clock)
    again.stage = Stage(types.SimpleNamespace(publish=lambda *a, **k: None))
    up.clock.t += 7200
    up.claude.wait = threading.Event()
    said = again.handle("open project Jarvis")
    assert "Four threads are working" in said and "I'm bringing it up to date" in said
    assert again.stage.card["project"]["read"] == NOW and again.stage.card["reading"]
    up.claude.wait.set()
    settle()
    assert again.stage.card["project"]["read"] == up.clock.t and not again.stage.card["reading"]


def test_a_reading_that_fails_says_so_and_keeps_the_old_screen(up):
    up.clock.t += 7200
    up.claude.fail = ClaudeError("signed out", "login")
    up.handle("open project Jarvis")
    settle()
    assert up.stage.card["project"]["read"] == NOW and up.stage.card["trouble"] and not up.stage.card["reading"]


def test_a_closed_screen_is_not_brought_back_by_a_reading(room):
    room.claude.wait = threading.Event()
    room.handle("open project Jarvis")
    assert room.handle("close the project") == "Gone."
    room.claude.wait.set()
    settle()
    assert "card" not in room.stage.open


def test_he_renews_only_while_the_computer_is_in_use_and_the_plan_has_room(up):
    n = len(up.claude.asked)
    up.clock.t += 7 * 3600
    up.look()
    up.last_request, up.used = lambda: up.clock.t - 60, lambda: 85
    up.look()
    up.used, up.playing = lambda: 10, lambda: True
    up.look()
    settle()
    assert len(up.claude.asked) == n
    up.playing = lambda: False
    up.look()
    settle()
    assert len(up.claude.asked) == n + 1


# ---------- threads ----------
def test_the_running_threads(up):
    said = up.handle("What threads are running?")
    assert said == "One thread is working in the Jarvis project, and one thread needs you: Pick a colour."
    assert up.handle("show me all the running threads") == said


def test_opening_a_thread_uses_its_real_address(up):
    assert up.handle("Open the login page thread") == "Opening it."
    assert up.opened == [f"https://claude.ai/code/project/{CHAN}?thread=cmsg_1"]
    assert up.handle("open a new thread") is None and up.handle("open the swimming thread") is None


@pytest.mark.parametrize("said", ["Give the pick a colour thread permission", "Approve the colour thread", "Let the colour thread go ahead", "tell the colour thread yes", "say yes to the colour thread"])
def test_a_yes_in_words_is_passed_on_after_he_has_asked(up, said):
    assert up.handle(said) is None
    a = up.action
    assert (a.tool, a.target) == ("project_send", "Jarvis") and "“Pick a colour”" in a.text and "yes" in a.text
    assert not up.claude.sent


@pytest.mark.parametrize("said", ["Give the newspaper thread permission", "Give the merge the newspaper thread my approval", "Let the colour thread merge it"])
def test_a_yes_that_takes_his_own_press_is_never_sent(up, said):
    answer = up.handle(said)
    assert "has to come from you" in answer and up.action is None and up.opened and not up.claude.sent


def test_a_yes_for_everything_goes_only_to_those_it_counts_for(up):
    assert up.handle("give all the threads permission") is None
    assert "Pick a colour" in up.action.text and "newspaper" not in up.action.text


def test_a_message_for_a_thread(up):
    assert up.handle("Tell the colour thread to use gold") is None
    assert up.action.text == "For the thread “Pick a colour”. Message from me: Use gold"
    up.handle("ask the login thread whether it is finished")
    assert "Question from me: Whether it is finished" in up.action.text


# ---------- previews ----------
def drawn(up, said="Show me what suggestion one would look like"):
    answer = up.handle(said)
    settle()
    return answer


def test_a_preview_is_drawn_and_nothing_is_built(up):
    assert "Let me draw it" in drawn(up)
    card = up.stage.card
    assert card["kind"] == "preview" and card["state"] == "ready" and card["title"] == "Rain check" and "not built" in card["text"]
    assert "Rain check" in up.page(card["page"]) and up.said == ["There it is, sir. A card with the rain on it. Shall I have it built?"]
    assert not up.claude.sent and up.claude.drawn[0][1]["model"].startswith("claude-opus")


@pytest.mark.parametrize("said", ["Show me what the rain check might look like", "show me suggestion one", "show me the first suggestion", "preview suggestion 1", "Show me how the rain check idea would look"])
def test_the_ways_of_asking_for_one(up, said):
    drawn(up, said)
    assert up.stage.card["title"] == "Rain check"


def test_something_he_did_not_suggest_can_be_drawn_too(up):
    drawn(up, "show me what a dark map of Amman would look like")
    assert up.stage.card["title"] == "Dark map of Amman"


@pytest.mark.parametrize("said", ["yes", "Yes, build it", "build it", "go ahead and build it", "start building"])
def test_a_yes_sends_it_to_be_built_once(up, said):
    drawn(up)
    assert up.answers(said)
    assert "I'm telling the Jarvis project to build it" in up.handle(said)
    settle()
    assert len(up.claude.sent) == 1 and "Please build this: Rain check" in up.claude.sent[0][1] and up.stage.card["state"] == "sent"
    assert up.handle(said) is None
    settle()
    assert len(up.claude.sent) == 1


@pytest.mark.parametrize("said", ["no", "not this one", "leave it", "don't build it"])
def test_a_no_builds_nothing(up, said):
    drawn(up)
    assert "leave it" in up.handle(said) and "card" not in up.stage.open and not up.claude.sent and up.handle("yes") is None


def test_a_late_yes_is_about_something_else_but_build_it_still_works(up):
    drawn(up)
    up.clock.t += 600
    assert up.handle("yes") is None and not up.answers("yes")
    assert up.handle("build it")
    settle()
    assert len(up.claude.sent) == 1


def test_a_yes_to_another_question_is_not_taken(up):
    drawn(up)
    assert up.handle("yes", asking=True) is None and not up.claude.sent


def test_a_message_that_does_not_go_can_be_tried_again(up):
    drawn(up)
    up.claude.fail = ClaudeError("no", "other")
    up.handle("build it")
    settle()
    assert "try again" in up.said[-1] and up.offer
    up.claude.fail = None
    up.handle("build it")
    settle()
    assert len(up.claude.sent) == 1


def test_a_message_that_may_have_arrived_is_not_offered_again(up):
    drawn(up)
    up.claude.fail = ClaudeError("Sending took longer than 60 seconds. It may still have arrived.", "timeout")
    up.handle("build it")
    settle()
    assert "may have arrived" in up.said[-1] and "try again" not in up.said[-1] and not up.offer


def test_a_change_and_another_go_draw_it_again(up):
    drawn(up)
    drawn(up, "make it blue")
    assert "make it blue" in up.claude.drawn[1][0].lower() and "The page as it was" in up.claude.drawn[1][0]
    drawn(up, "draw it another way")
    assert "different approach" in up.claude.drawn[2][0]


def test_a_kept_preview_comes_back_without_drawing(up):
    drawn(up)
    up.handle("open project Jarvis")
    settle()
    assert up.stage.card["project"]["drawn"] == [True, False]
    assert "Shall I have it built?" in up.handle("show me suggestion one") and len(up.claude.drawn) == 1


@pytest.mark.parametrize("page", ["", "sorry", "<p>short</p>"])
def test_a_drawing_that_is_no_page_is_not_shown(up, page):
    up.claude.page = page
    drawn(up)
    assert up.stage.card["state"] == "failed" and "another go" in up.said[-1] and up.offer is None and up.handle("yes") is None


def test_nothing_live_is_left_in_a_page():
    page = clean_page("```html\n" + PAGE.replace("<body>", '<body onload="go()"><script>go()</script><SCRIPT src=x></SCRIPT ><iframe src="http://x"></iframe><img src=x onerror=go()>'
                                                 '<meta http-equiv="refresh" content="0;url=http://x"><link rel=stylesheet href="http://x"><form action=x>') + "\n```").lower()
    assert not any(w in page for w in ("<script", "onload", "onerror", "<iframe", "refresh", "<link", "<form", "```")) and page.startswith("<!doctype html>")


def test_the_display_serves_a_preview_that_can_reach_nothing(up):
    drawn(up)
    hud = Hud(load_config(), port=0)
    hud.brain = types.SimpleNamespace(room=up)
    hud.start(open_window=False)
    try:
        url = f"http://127.0.0.1:{hud.port}/api/preview?n="
        with urllib.request.urlopen(url + up.stage.card["page"], timeout=5) as got:
            policy = got.headers["Content-Security-Policy"]
            assert "Rain check" in got.read().decode()
        assert policy.startswith("sandbox;") and "default-src 'none'" in policy and "script" not in policy
        for wrong in ("", "../.jarvis_projects", "0" * 12):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(url + wrong, timeout=5)
    finally:
        hud.stop()


# ---------- linking ----------
def test_a_project_that_is_not_linked_says_how(room):
    said = room.handle("open project Physics")
    assert "I'm not linked to a project called Physics" in said and "session link" in room.stage.card["text"]


def test_linking_one(room, tmp_path):
    linked = []
    room.link = lambda name, session: linked.append((name, session)) or room.projects
    room.projects.projects.append(Project("Physics", "session_9x"))
    assert room.handle("link project Physics https://claude.ai/code/session_9x").startswith("Linked.")
    settle()
    assert linked == [("Physics", "session_9x")] and room.stage.card["title"] == "Physics" and room.claude.asked == ["session_9x"]
    cfg = types.SimpleNamespace(codex={"workspace": str(tmp_path)}, path=lambda p: tmp_path)
    assert kept_links(cfg) == {"Physics": "session_9x"}


def test_a_link_he_was_told_is_newer_than_the_settings():
    cfg = types.SimpleNamespace(raw={"projects": {"links": {"shopapp": "session_old"}}})
    p = make_projects(cfg, FakeClaude(), more={"ShopApp": "session_new"})
    assert [(x.name, x.session) for x in p.projects] == [("ShopApp", "session_new")]


# ---------- through Jarvis ----------
@pytest.fixture
def jarvis():
    cfg = load_config()
    cfg.raw["projects"] = {"links": {"Jarvis": "session_1"}, "report_back": False}
    b = Brain(cfg, ask=lambda *a, **k: "", claude=FakeClaude(), actions=ActionRunner(None, None, settle_seconds=0))
    b.show_on(Stage(types.SimpleNamespace(publish=lambda *a, **k: None)))
    b.instant("open project Jarvis")
    settle()
    return b


def test_through_jarvis_a_thread_is_answered_only_after_his_yes(jarvis):
    reply = jarvis.instant("Give the colour thread permission")
    assert reply.text.endswith("Shall I send it?") and not jarvis.room.claude.sent
    jarvis.instant("yes")
    assert len(jarvis.room.claude.sent) == 1


def test_through_jarvis_a_preview_is_built_after_a_yes_and_written_down(jarvis):
    jarvis.instant("show me suggestion two")
    settle()
    assert jarvis.answers_question("yes") and not jarvis.answers_question("pass the salt")
    assert "build it" in jarvis.instant("yes").text
    settle()
    assert len(jarvis.room.claude.sent) == 1 and "Jarvis project" in jarvis.instant("What did you do today?").text


def test_through_jarvis_the_first_project_can_be_linked_by_telling_him():
    cfg = load_config()
    b = Brain(cfg, ask=lambda *a, **k: "", claude=FakeClaude(), actions=ActionRunner(None, None, settle_seconds=0))
    b.show_on(Stage(types.SimpleNamespace(publish=lambda *a, **k: None)))
    assert b.projects is None
    assert b.instant("link project ShopApp session_77").text.startswith("Linked")
    settle()
    assert b.projects.names == ["ShopApp"] and b.actions.projects is b.projects and b.stage.card["project"]
