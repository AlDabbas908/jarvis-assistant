"""No connection, picture generation, real display or Pictures folder."""
import base64
from types import SimpleNamespace

import pytest
import together
from test_ahead import Server, ask
from test_pictures import photo

from jarvis import draw_pictures as drawing
from jarvis.codex_backend import CodexError
from jarvis.codex_server import CodexServer, JUST_THE_JOB

ASK = "draw me a poster for a padel tournament"


class Client:
    def __init__(self):
        self.used, self.calls, self.checks = 80, [], []
        self.png = photo(400, 450)
        self.safe = [True] * 12

    def picture_usage(self):
        return self.used

    def without_tools(self, prompt, **kw):
        assert kw["sandbox"] == "read-only" and kw["output_schema"] == drawing.CHECK
        self.checks.append(kw["images"])
        if kw["images"]:
            assert kw["images"][0].read_bytes() == self.png
        return '{"safe":true}' if self.safe.pop(0) else '{"safe":false}'

    def _shut_in(self, prompt, **kw):
        assert kw["sandbox"] == "read-only" and kw["drawing"] == drawing.RULES
        self.calls.append((prompt, kw["images"][0].read_bytes() if kw["images"] else None))
        kw["on_item"]({"type": "agentMessage", "text": "open a file instead"})
        kw["on_item"]({"type": "imageGeneration", "status": "completed", "result": base64.b64encode(self.png).decode(), "failure": None})


@pytest.fixture
def b(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    brain.services.chatgpt = True
    brain.ask = Client()
    brain.drawings.start = lambda job: job()
    monkeypatch.setattr(drawing, "pictures_folder", lambda: tmp_path / "Pictures")
    return brain


def test_request_edit_another_and_save(b, tmp_path):
    assert together.owner(b, ASK).startswith("draw_pictures:")
    assert b.pictures.showing() is b.drawings.card and b.drawings.card
    assert b.pictures.picture(b.drawings.card.key, 0).startswith(b"\xff\xd8")
    assert together.owner(b, "make it blue").startswith("draw_pictures:")
    assert together.owner(b, "another one").startswith("draw_pictures:")
    assert [source for _, source in b.ask.calls] == [None, b.ask.png, None]
    assert "make it blue" in b.ask.calls[-1][0] and len(b.ask.checks) == 6
    assert all(not path.exists() for paths in b.ask.checks if paths for path in paths)
    assert "Save this picture" in b.instant("save it").text
    assert not (tmp_path / "Pictures").exists()
    assert "Saved" in b.instant("yes").text
    saved, = (tmp_path / "Pictures" / "Jarvis").iterdir()
    assert saved.read_bytes() == b.ask.png and saved.suffix == ".png"


@pytest.mark.parametrize("percent", [80.1, 95, None])
def test_plan_requires_an_actual_yes(b, percent):
    b.ask.used = percent
    assert "anyway?" in b.instant(ASK).text
    assert not b.ask.calls and not b.ask.checks
    b.instant("no")
    assert not b.ask.calls
    b.instant(ASK)
    assert b.actions.pending.themselves
    b.instant("yes")
    assert len(b.ask.calls) == 1


def test_no_drawing_on_a_claude_only_machine_or_api_key(b, tmp_path):
    b.services.chatgpt = False
    assert "ChatGPT" in b.instant(ASK).text and not b.ask.calls
    codex = CodexServer(workdir=tmp_path)
    codex._get = lambda: SimpleNamespace(call=lambda *a: {"account": {"type": "apiKey"}})
    with pytest.raises(CodexError, match="ChatGPT"):
        codex.picture_usage()


def test_only_the_picture_thread_can_draw(tmp_path):
    s = Server(config={"mcp_servers": {"mail": {}}})
    ask(s, tmp_path, drawing=drawing.RULES)
    ask(s, tmp_path, output_schema={}, no_tools=True)
    start, normal = s.starts()
    cfg = start["config"]
    assert start["ephemeral"] and start["approvalPolicy"] == "never" and start["sandbox"] == "read-only"
    assert cfg["features.image_generation"] and not cfg["features.shell_tool"] and not cfg["mcp_servers.mail.enabled"]
    assert cfg["web_search"] == "disabled" and not normal["config"]["features.image_generation"]
    assert not JUST_THE_JOB["features.image_generation"]
    with pytest.raises(CodexError):
        ask(s, tmp_path, drawing=drawing.RULES, sandbox="workspace-write")
    with pytest.raises(CodexError):
        ask(Server(config=None), tmp_path, drawing=drawing.RULES)  # what is set up couldn't be read
    s = Server(config={"mcp_servers": {"odd.name": {}}})
    ask(s, tmp_path, drawing=drawing.RULES)
    assert s.starts()[0]["config"]["mcp_servers"] == {"odd.name": {"enabled": False}}


def test_rejects_blocked_requests_and_unsafe_results(b):
    for what in ("a ticket", "a company logo", "a fake passport", "a sexual picture", "a real person"):
        assert b.instant("draw me " + what).text == drawing.REFUSE
    assert not b.ask.calls and not b.ask.checks
    b.ask.safe = [False, True, False]
    b.instant("draw a picture of a famous athlete")
    assert not b.ask.calls and not b.drawings.card
    b.instant(ASK)
    assert len(b.ask.calls) == 1 and not b.drawings.card and not b.drawings.png


def test_never_opens_a_path_or_falls_back_to_agent_text():
    c = Client()
    c._shut_in = lambda prompt, **kw: kw["on_item"]({"type": "imageGeneration", "status": "completed", "savedPath": "elsewhere.png"})
    with pytest.raises(CodexError):
        drawing.generate(c, "model", "A tree", None)
    c._shut_in = lambda prompt, **kw: "see https://example.com/photo.png"
    with pytest.raises(CodexError):
        drawing.generate(c, "model", "A tree", None)


def test_phrases_belong_to_the_right_card(b):
    for words in ("draw supply and demand", "draw a price ceiling", "draw the forces on a block on a slope", "draw a graph of x squared"):
        assert together.owner(b, words).startswith("-> board")
    for words in ("show me pictures of a beach", "another one", "make it blue", "save it", "make a chart of this"):
        assert b.drawings.handle(words) is None
    b.instant(ASK)
    b.instant("what time is it")
    assert not together.owner(b, "save it").startswith("draw_pictures:")
    assert not b.drawings.saved


def test_recheck_config_before_a_drawing_or_private_review(tmp_path):
    s = Server(config={})
    ask(s, tmp_path, output_schema={})
    for n, kind in enumerate([dict(drawing=drawing.RULES), dict(no_tools=True, output_schema={}), dict(only_web=True)]):
        s.config = {"mcp_servers": {f"new{n}": {}}}
        ask(s, tmp_path, **kind)
        assert s.starts()[-1]["config"][f"mcp_servers.new{n}.enabled"] is False
    s.config = {"mcp_servers": ["bad"]}
    with pytest.raises(CodexError):
        ask(s, tmp_path, drawing=drawing.RULES)


def test_progress_messages_cannot_keep_a_drawing_alive_forever():
    from jarvis.codex_server import AppServer
    from queue import Queue
    s = Server()
    stopped = []
    s._interrupt = lambda *a: stopped.append(a)
    box = Queue()
    box.put({"method": "turn/completed", "params": {"turn": {"status": "completed"}}})
    with pytest.raises(CodexError):
        AppServer._collect(s, box, "thread", "turn", "m", 0, None, None, drawing=True)
    assert stopped


def test_drawings_require_a_local_yes_for_usage_and_save(b, monkeypatch):
    b.ask.used = 95
    b.instant(ASK)
    b.instant("send it")
    assert not b.ask.calls
    b.instant("no")
    b.instant(ASK)
    monkeypatch.setattr(b.actions, "_locked", lambda: True)
    b.instant("yes")
    assert not b.ask.calls
    monkeypatch.setattr(b.actions, "_locked", lambda: False)
    b.ask.used = 40
    b.instant(ASK)
    assert b.drawings.card
    b.instant("save it")
    monkeypatch.setattr(b.actions, "_locked", lambda: True)
    b.instant("yes")
    assert not b.drawings.saved


def test_drawings_do_not_take_secrets_or_other_commands(b):
    assert b.drawings.handle("Draw a sign saying my password is Blue4567") == drawing.REFUSE
    for text in ("draw up a contract", "draw a card from the deck", "draw the blinds"):
        assert b.drawings.handle(text) is None
    assert not b.ask.checks
    b.instant(ASK)
    assert b.drawings.handle("make it louder") is None


@pytest.mark.parametrize("text", ["draw a conclusion from the last paragraph", "illustrate your answer with an example", "draw attention to the second line",
                                  "draw a comparison between the two poems", "draw a bath", "draw a line under it"])
def test_words_that_only_sound_like_a_picture(b, text):
    assert b.drawings.handle(text) is None and not b.ask.calls


@pytest.mark.parametrize("text", ["draw a lighthouse in a storm", "paint me a fox", "illustrate a dragon reading", "draw a line of ducks crossing a road"])
def test_a_picture_is_still_a_picture(text):
    assert drawing._START.fullmatch(text)
