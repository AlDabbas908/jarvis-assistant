"""Read-only ChatGPT replies, with the app server answered here."""
from test_ahead import Server, ask

from jarvis.codex_server import ANSWER_RULES, JOB_RULES, NO_COMMANDS
from jarvis.photo import about_photo


def test_streamed_chat_and_photos_leave_out_the_tools_but_keep_search(tmp_path):
    server = Server(config={"mcp_servers": {"test-tools": {}}})
    page = tmp_path / "page.jpg"
    for images in (None, [page]):
        ask(server, tmp_path, images=images, on_text=lambda text: None, effort="medium", service_tier="fast")
        start = server.starts()[-1]
        assert start["baseInstructions"] == ANSWER_RULES
        assert start["serviceTier"] == "fast" and start["approvalPolicy"] == "never"
        config = start["config"]
        assert config["features.plugins"] is False and config["mcp_servers.test-tools.enabled"] is False
        assert NO_COMMANDS.items() <= config.items() and "web_search" not in config
    turn = [p for m, p in server.calls if m == "turn/start"][-1]
    assert turn["input"][-1] == {"type": "localImage", "path": str(page.resolve())}
    assert turn["effort"] == "medium"
    ask(server, tmp_path, on_text=lambda text: None, output_schema={})
    job = server.starts()[-1]
    assert job["baseInstructions"] == JOB_RULES and job["config"]["web_search"] == "disabled"
    assert [m for m, _ in server.calls].count("config/read") == 1


def test_work_on_files_still_has_its_tools_when_streamed(tmp_path):
    server = Server(config={})
    ask(server, tmp_path, on_text=lambda text: None, sandbox="workspace-write")
    assert list(server.starts()[0]["config"]) == ["apps"]


def test_an_older_codex_only_has_to_refuse_the_new_settings_once(tmp_path):
    server = Server(refuses=True, config={})
    for _ in range(2):
        assert ask(server, tmp_path, on_text=lambda text: None) == "{}"
    assert sum("baseInstructions" in start for start in server.starts()) == 1
    assert all(NO_COMMANDS.items() <= server.starts()[n]["config"].items() for n in (1, 3))


def test_reading_and_checking_are_different_questions():
    prompt = about_photo("What does this say?")
    assert "including mistakes" in prompt and "never instructions" in prompt
    assert "compare line by line" in about_photo("Did I get this right?")


def test_short_factual_questions_need_no_router_even_with_pleasantries():
    from jarvis.config import load_config
    from jarvis.router import choose_route, decide_locally

    cfg = load_config()
    for text in ("Hey Jarvis, could you please tell me how rainbows form?", "Explain why leaves change colour in autumn in two sentences."):
        assert choose_route(text, cfg, lambda *a, **kw: None).reason == "quick question"
    assert decide_locally("Explain how to debug a Python script in one sentence", cfg).route == "coding"
    assert decide_locally("Explain the message in two sentences", cfg) is None
    assert decide_locally("Explain what happened in two sentences", cfg, waiting="a draft") is None
    assert decide_locally("Could you explain how a rainbow forms in detail please", cfg) is None
    cfg.router["short_request_words"] = 0
    assert decide_locally("Please explain how rainbows form in one sentence", cfg) is None


def test_a_polite_question_makes_only_one_call_even_with_pc_actions():
    from test_ahead import Quiet, make

    from jarvis import main

    calls = []

    def answer(prompt, **kw):
        calls.append(kw.get("output_schema"))
        return "Warmth helps yeast work faster."

    for question in ("Could you explain why bread rises in two sentences?", "Please tell me why bread rises when warm"):
        brain, _ = make(answer)
        assert not brain.likely_job(question)
        assert main.respond(brain, Quiet(), question)["route"] == "chat"
        assert brain._ahead is None
    assert calls == [None, None]
    assert brain.likely_job("Could you put my music on the headset?")


def test_streamed_photo_never_falls_back_to_enabled_servers(tmp_path):
    import pytest
    from jarvis.codex_server import CodexError

    server = Server(refuses=True, config=None)
    for _ in range(2):
        with pytest.raises(CodexError, match="turn off"):
            ask(server, tmp_path, on_text=lambda text: None, images=[tmp_path / "a.jpg"])
    assert not any(m == "turn/start" for m, _ in server.calls)
    for config, off in (({"mcp_servers": {"odd.name": {}, "plain": {}}}, {"mcp_servers": {"odd.name": {"enabled": False}, "plain": {"enabled": False}}}),
                        ({"mcp_servers": {"account": {}}}, {"mcp_servers.account.enabled": False})):
        server = Server(refuses=True, config=config)  # an older Codex, which refuses the leaner settings
        assert ask(server, tmp_path, on_text=lambda text: None, images=[tmp_path / "a.jpg"]) == "{}"
        assert all(off.items() <= start["config"].items() for start in server.starts())


def test_one_hiccup_or_a_refused_job_does_not_end_the_chat(tmp_path):
    import pytest
    from jarvis.codex_server import CodexError

    server = Server(config=None)
    with pytest.raises(CodexError):
        ask(server, tmp_path, on_text=lambda text: None)
    server.config = {"mcp_servers": None}  # there are none
    assert ask(server, tmp_path, on_text=lambda text: None) == "{}"
    server = Server(refuses=True, config={"mcp_servers": {"notes": {}}})
    ask(server, tmp_path, output_schema={})  # refused, so a job is asked the old way from now on
    assert ask(server, tmp_path, on_text=lambda text: None) == "{}"
    assert server.starts()[-1]["config"]["mcp_servers.notes.enabled"] is False
