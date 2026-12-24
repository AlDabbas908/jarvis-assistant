"""Claude alongside ChatGPT: the Claude Code process, and choosing between the two."""
import json
import re
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from jarvis import claude_backend, main as jmain
from jarvis.brain import Brain
from jarvis.claude_backend import _model, _Process, ClaudeCode, ClaudeError
from jarvis.codex_backend import CodexError, no_chatgpt
from jarvis.config import load_config
from jarvis.main import NullBus
from jarvis.personality import normalize
from jarvis.services import CHATGPT, CLAUDE, Services, asked_for
from jarvis.usage import Meter, codex_meters

FAKE = Path(__file__).with_name("fake_claude.py")


# --- the Claude Code process ---------------------------------------------------
@pytest.fixture
def claude(tmp_path, monkeypatch):
    real = claude_backend._Process
    monkeypatch.setattr(claude_backend, "find_claude", lambda command: "claude")
    monkeypatch.setattr(claude_backend, "_Process",
                        lambda args, cwd, **kw: real([sys.executable, str(FAKE), *args[1:]], cwd, **kw))
    c = ClaudeCode(workdir=tmp_path, timeout=20)
    yield c
    c.close()


def test_answer_is_streamed_and_usage_noted(claude, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")  # must not reach Claude Code
    got = []
    assert claude("hello", model="claude-sonnet", on_text=got.append) == "Good evening."
    assert "".join(got) == "Good evening."
    assert claude.meters["five_hour"].now() == 50


def test_schema_reply_is_json(claude):
    assert json.loads(claude("x", model="claude-sonnet", output_schema={"type": "object"})) == {"route": "writing"}


def test_pictures_are_sent_along(claude, tmp_path):
    (tmp_path / "s.png").write_bytes(b"123456")
    assert claude("what is this", model="claude-opus", images=[tmp_path / "s.png"]) == "image:8 what is this"


@pytest.mark.parametrize("mode", ["limit", "login"])
def test_failures_have_a_kind(claude, monkeypatch, mode):
    monkeypatch.setenv("FAKE_CLAUDE", mode)
    with pytest.raises(ClaudeError) as e:
        claude("hello", model="claude-sonnet")
    assert e.value.kind == mode
    assert "Claude" in jmain.spoken_error(e.value, "sir") and "ChatGPT" not in jmain.spoken_error(e.value, "sir")


def test_crash_says_why_and_timeout_ends(claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE", "crash")
    with pytest.raises(ClaudeError, match="unknown option '--restricted'"):
        claude("hello", model="claude-sonnet")
    monkeypatch.setenv("FAKE_CLAUDE", "hang")
    claude.timeout = 0.5
    with pytest.raises(ClaudeError) as e:
        claude("hello", model="claude-sonnet")
    assert e.value.kind == "timeout"


def test_each_step_with_a_connector_is_asked_about(claude, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE", "asks")
    got = claude.with_connectors("x", model="claude-fable", effort="low", schema={"type": "object"}, timeout=10, may=lambda tool, args: "" if "Spotify" in tool else "Not that.")
    assert [(a["request_id"], a["response"]) for a in got["answers"]] == [("r0", {"behavior": "allow", "updatedInput": {"n": 0}}), ("r1", {"behavior": "deny", "message": "Not that."})]


def test_usage_report(claude):
    claude.read_usage()
    assert {(m.kind, m.percent, m.model) for m in claude.meters.values()} == {
        ("session", 12, ""), ("weekly_all", 34, ""), ("weekly_scoped", 95, "Opus")}


def test_kept_ready_process_is_used_and_replaced(claude):
    claude.keep_ready(model="claude-sonnet")
    args = claude._args("claude-sonnet", "low", "read-only", None)

    def waiting():
        for _ in range(100):
            if claude._ready[args]:
                return claude._ready[args]
            time.sleep(0.05)
    first = waiting()
    assert claude("hello", model="claude-sonnet") == "Good evening."
    assert not first.alive
    assert waiting() is not first


def test_only_a_file_making_route_gets_file_tools(claude):
    def tools(sandbox):
        args = claude._args("claude-opus", "low", sandbox, None)
        assert args[args.index("--model") + 1] == "claude-opus-5-6"  # its own "opus" may be an older one
        return args[args.index("--tools") + 1]
    assert tools("read-only") == "WebSearch"
    assert "Write" in tools("workspace-write") and "Bash" not in tools("workspace-write")
    full = claude._args("claude-opus-5-5", "low", "read-only", None)
    assert full[full.index("--model") + 1] == "claude-opus-5-5"


# --- choosing ------------------------------------------------------------------
class Fake:
    """An ask function for either service: records calls, answers or fails."""
    streams = True

    def __init__(self, answer="ok", error=None):
        self.answer, self.error, self.calls, self.meters = answer, error, [], {}

    def __call__(self, prompt, on_text=None, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        if on_text:
            on_text(self.answer)
        return self.answer

    def read_usage(self):
        return list(self.meters.values())


def pair(gpt=0.0, claude=0.0, **kw):
    cfg = load_config()
    codex, cl = Fake("from gpt", kw.get("gpt_error")), Fake("from claude", kw.get("claude_error"))
    cl.meters = {"seven_day": Meter("weekly_all", claude)}
    s = Services(cfg, lambda: codex, cl)
    s.meters[CHATGPT] = [Meter("weekly_all", gpt)]
    s._read_at = time.time()
    return cfg, s, codex, cl


@pytest.mark.parametrize("route,gpt,claude,service", [
    ("chat", 0, 0, CLAUDE),           # preferred
    ("pc", 0, 0, CLAUDE),
    ("pc", 20, 86, CLAUDE),           # there is still some of it left to use
    ("reasoning", 20, 86, CLAUDE),
    ("chat", 10, 86, CLAUDE),
    ("chat", 10, 98, CHATGPT),        # as good as gone
    ("pc", 10, 98, CHATGPT),
    ("pc", 99, 98, CLAUDE),           # but ChatGPT has less still
])
def test_choice_follows_preference_and_usage(route, gpt, claude, service):
    cfg, s, *_ = pair(gpt, claude)
    r, _why = s.choose(cfg.routes[route])
    assert r.service == service
    assert r.model.startswith("claude-" if service == CLAUDE else "gpt-")


@pytest.mark.parametrize("gpt,claude,service", [(0, 0, CHATGPT), (40, 20, CLAUDE), (20, 60, CHATGPT), (98, 11, CLAUDE)])
def test_a_balanced_route_goes_where_more_is_left(gpt, claude, service):
    cfg, s, *_ = pair(gpt, claude)
    assert s.choose(replace(cfg.routes["pc"], prefer="balanced"))[0].service == service


def test_screen_control_stays_on_opus():
    cfg = load_config()
    gpt, cl = Fake("gpt"), Fake("claude")
    cl.meters = {"seven_day": Meter("weekly_all", 98)}  # past switch_at, where other requests move over
    services = Services(cfg, lambda: gpt, cl)
    from jarvis.actions import make_runner

    ask = make_runner(cfg, codex=gpt, services=services).screen.ask
    assert ask("look", images=["s.png"], output_schema={}) and not gpt.calls
    assert cl.calls[-1]["model"] == "claude-opus" and cl.calls[-1]["images"] == ["s.png"]
    cl.error = ClaudeError("limit", "limit")  # Claude can't answer: ChatGPT gets the same picture
    ask("look", images=["s.png"], output_schema={})
    assert gpt.calls[-1]["model"] == "gpt-6.2-sol" and gpt.calls[-1]["images"] == ["s.png"]


def test_things_in_3d_stay_on_opus():
    from jarvis.solids import make_solids

    cfg, s, codex, cl = pair(claude=98)  # past switch_at too
    solids = make_solids(cfg, s)
    assert solids.ask("build a bicycle", {}) == "from claude" and cl.calls[-1]["model"] == "claude-opus" and not codex.calls
    cl.error = ClaudeError("limit", "limit")
    assert solids.ask("build a bicycle", {}) == "from gpt"


def test_a_reset_window_and_other_models_limits_do_not_count():
    cfg, s, _, cl = pair(0, 0)
    cl.meters = {"a": Meter("session", 100, time.time() - 5), "b": Meter("weekly_scoped", 100, None, "Opus")}
    assert s.used(CLAUDE, "claude-sonnet") == 0
    assert s.used(CLAUDE, "claude-opus") == 100


def alone(service, error=None):
    """Someone who has only one of the two."""
    cfg = load_config()
    cfg.raw["claude"] = {**cfg.claude, "enabled": service == CLAUDE}
    cfg.raw["codex"] = {**cfg.codex, "enabled": service == CHATGPT}
    fake = Fake("hello", error)
    return cfg, fake, Services(cfg, lambda: fake if service == CHATGPT else no_chatgpt, fake if service == CLAUDE else None)


@pytest.mark.parametrize("service", [CHATGPT, CLAUDE])
def test_every_route_works_with_only_one_of_them(service):
    cfg, fake, s = alone(service)
    for route in [*cfg.routes.values(), replace(cfg.routes["pc"], claude_model="")]:
        for asked in ("", CHATGPT, CLAUDE):
            chosen, _ = s.choose(route, asked)
            assert chosen.service == service and chosen.model.startswith("claude-" if service == CLAUDE else "gpt-")
            assert s.ask(route, chosen, "hi").text == "hello"
    assert s.ask_fn({"model": "gpt-6.2-sol"}, "something with no Claude model")("hi", model="gpt-6.2-sol") == "hello"
    s.warm()
    s.refresh()
    s.close()


def test_with_only_claude_he_says_so():
    _, _, s = alone(CLAUDE)
    assert s.about_choice("use ChatGPT from now on") == "ChatGPT isn't set up on this PC, so it has to be Claude."
    assert "Claude" in s.usage_reply("how much usage do i have left") and "ChatGPT" not in s.usage_reply("how much usage do i have left")


def test_a_free_chatgpt_plan_moves_to_the_model_it_has():
    cfg, fake, s = alone(CHATGPT)
    route = cfg.routes["reasoning"]

    def only_luna(prompt, model, **kw):
        fake.calls.append({"model": model, **kw})
        if model != "gpt-6-luna":
            raise CodexError("not on this plan", "model")
        return "from luna"
    s._codex = lambda: only_luna
    assert s.ask(route, s.choose(route)[0], "hi").text == "from luna"
    assert "service_tier" not in fake.calls[-1]
    fake.calls.clear()
    assert s.ask(route, s.choose(route)[0], "hi").text == "from luna" and len(fake.calls) == 1  # and it is remembered


def test_limit_moves_to_the_other_service_and_stays_there():
    cfg, s, codex, cl = pair(claude=100, claude_error=ClaudeError("hit", "limit"))
    route = cfg.routes["chat"]
    said = []
    got = s.ask(route, s.choose(route)[0], "hi", on_text=said.append, sandbox="read-only")
    assert (got.text, got.route.service, said) == ("from gpt", CHATGPT, ["from gpt"])
    assert s.choose(route)[0].service == CHATGPT
    assert s.choose(route, CLAUDE)[0].service == CLAUDE  # still tried when asked for by name


def with_fable(route):
    """A route that names Fable, as none does by default."""
    return replace(route, claude_model="fable")


def low_on_fable(percent):
    return {"seven_day": Meter("weekly_all", 30), "f": Meter("weekly_scoped", percent, None, "Fable")}


@pytest.mark.parametrize("route,lighter", [("chat", "claude-sonnet"), ("writing", "claude-opus"), ("reasoning", "claude-opus")])
def test_a_lighter_claude_stands_in_once_fables_own_limit_runs_low(route, lighter):
    cfg, s, _, cl = pair(gpt=96)
    cl.meters = low_on_fable(78)
    named = with_fable(cfg.routes[route])
    assert s.choose(named)[0].model == "claude-fable"
    cl.meters = low_on_fable(97)  # the rest of the plan has plenty left, so it stays on Claude
    r = s.choose(named)[0]
    assert (r.service, r.model) == (CLAUDE, lighter)


def test_the_lighter_one_answers_when_both_plans_run_low():
    cfg, s, *_ = pair(gpt=99, claude=98)
    assert s.choose(cfg.routes["chat"])[0].model == "claude-sonnet"


@pytest.mark.parametrize("kind", ["model", "limit"])  # a plan without Fable, or its own limit reached before the usage was read
def test_without_fable_the_same_plan_answers_and_goes_on_answering(kind):
    cfg, s, codex, cl = pair(claude=30)
    asked = []

    def answer(prompt, model, on_text=None, **kw):
        asked.append(model)
        if model == "claude-fable":
            raise ClaudeError("no", kind)
        return "from claude"
    answer.meters = cl.meters
    s.claude = answer
    route = with_fable(cfg.routes["chat"])
    got = s.ask(route, s.choose(route, CLAUDE)[0], "hi", asked=CLAUDE)
    assert (got.text, got.route.model) == ("from claude", "claude-sonnet")  # and no "Claude isn't available"
    s.ask(route, s.choose(route)[0], "hi")
    assert asked == ["claude-fable", "claude-sonnet", "claude-sonnet"] and not codex.calls


def test_the_claude_kept_waiting_changes_with_the_model():
    cfg, s, _, cl = pair()
    calls = []
    cl.keep_ready = lambda model, **k: calls.append(f"keep {model}")
    cl.let_go = lambda model, **k: calls.append(f"let go {model}")
    s.warm([(with_fable(cfg.routes[r]), {}) for r in ("chat", "pc")])
    assert calls == ["keep claude-fable", "keep claude-fable"]
    cl.meters = low_on_fable(98)
    s.refresh()
    s.refresh()
    assert calls[2:] == ["keep claude-sonnet", "keep claude-sonnet", "let go claude-fable", "let go claude-fable"]


def test_no_second_answer_after_a_timeout_or_once_speaking():
    cfg, s, codex, _ = pair(claude_error=ClaudeError("slow", "timeout"))
    route = cfg.routes["chat"]
    with pytest.raises(ClaudeError):
        s.ask(route, s.choose(route)[0], "hi")
    assert not codex.calls

    def half(prompt, on_text=None, **kw):
        on_text("Well, ")
        raise ClaudeError("gone")
    half.meters = {}
    s.claude = half
    with pytest.raises(ClaudeError):
        s.ask(route, s.options(route)[CLAUDE], "hi", on_text=lambda t: None)
    assert not codex.calls


def test_fast_mode_only_for_chatgpt():
    cfg, s, codex, cl = pair()
    route = cfg.routes["writing"]
    for r in s.options(route).values():
        s.ask(route, r, "hi")
    assert codex.calls[0]["service_tier"] == "fast" and "service_tier" not in cl.calls[0]


def test_without_claude_nothing_changes():
    cfg = load_config()
    codex = Fake("from gpt")
    b = Brain(cfg, ask=codex, actions=None)
    assert b.services.claude is None
    assert b.answer("write a poem").text == "from gpt"
    assert b.instant("how much claude usage do i have left").text == "Claude isn't set up here."


@pytest.mark.parametrize("said,service,rest", [
    ("Ask Claude to write a poem", CLAUDE, "write a poem"),
    ("Jarvis, can you ask Claude what a monad is?", CLAUDE, "what a monad is?"),
    ("ask cloud to write a poem", CLAUDE, "write a poem"),
    ("ask Claude about black holes", CLAUDE, "Tell me about black holes"),
    ("use ChatGPT for this: plan my week", CHATGPT, "plan my week"),
    ("have Chat GPT write me an essay", CHATGPT, "write me an essay"),
    ("Write a haiku using Claude.", CLAUDE, "Write a haiku"),
    ("How do I write code using Claude?", "", None),
    ("use cloud storage for my photos", "", None),
    ("open Claude", "", None),
    ("what is Claude", "", None),
])
def test_asking_for_one_by_name(said, service, rest):
    assert asked_for(said) == (service, said if rest is None else rest)


def brain_with(codex, cl):
    b = Brain(load_config(), ask=codex, claude=cl, actions=None)
    b.services._read_at = time.time()
    return b


class Quiet:
    speaking = type("E", (), {"is_set": lambda self: False})()

    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text if isinstance(text, str) else " ".join(text))


def test_a_request_by_name_is_answered_by_that_service():
    codex, cl = Fake("from gpt"), Fake("from claude")
    b, sp = brain_with(codex, cl), Quiet()
    jmain.respond(b, sp, "ask ChatGPT to write me a short poem", NullBus())
    assert codex.calls and not cl.calls
    assert "from gpt" in sp.said
    assert b.history[-1][0] == "write me a short poem"


def test_he_says_so_when_the_one_asked_for_cannot_answer():
    codex, cl = Fake("A poem."), Fake(error=ClaudeError("signed out", "login"))
    b, sp = brain_with(codex, cl), Quiet()
    jmain.respond(b, sp, "ask Claude to write me a short poem", NullBus())
    assert any("Claude isn't available, so I asked ChatGPT. A poem." in s for s in sp.said)


def test_both_failing_can_be_tried_again_by_name():
    b = brain_with(Fake(error=CodexError("x", "limit")), Fake(error=ClaudeError("y", "limit")))
    jmain.respond(b, Quiet(), "ask Claude to write me a short poem", NullBus())
    assert b.retry("try again") == "ask Claude to write me a short poem"


def test_router_question_can_go_to_claude():
    codex, cl = Fake("{}"), Fake('{"route": "reasoning", "reason": "hard"}')
    b = brain_with(codex, cl)
    unclear = "tell me whether the northern road is likely to be any good for the lot of us tonight"
    assert b.local_route(unclear) is None
    assert b.route(unclear).route == "reasoning"
    assert cl.calls[0]["model"] == "claude-sonnet" and "output_schema" in cl.calls[0]


def test_usage_question():
    codex, cl = Fake(), Fake()
    codex.meters = {"w": Meter("weekly_all", 83, time.time() + 3 * 86400)}
    cl.meters = {"s": Meter("session", 12), "w": Meter("weekly_all", 11)}
    b = brain_with(codex, cl)
    said = b.instant("How much usage do I have left?").spoken
    assert "ChatGPT is 83% used for this week, and resets on " in said
    assert "Claude is 12% used for this session and 11% used for this week." in said
    assert "ChatGPT" not in b.instant("how much Claude usage do I have left").spoken
    assert b.services.usage_reply(normalize("how much memory usage is normal")) is None
    assert b.services.usage_reply(normalize("what's the limit")) is None


def test_codex_meters():
    reply = {"rateLimits": {"primary": {"usedPercent": 83, "windowDurationMins": 10080, "resetsAt": 1}, "secondary": None}}
    assert [(m.kind, m.percent) for m in codex_meters(reply)] == [("weekly_all", 83)]
    assert codex_meters({**reply, "ordinaryUsageAllowed": False})[0].percent == 100


def test_bad_preference_is_refused(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("routes: {chat: {model: m, prefer: gemini}}")
    with pytest.raises(ValueError, match="prefer"):
        load_config(p)


def test_mostly_opus_and_never_fable_by_default():
    """Sonnet and Opus only for now, mostly Opus. A setting that is missing comes to the same."""
    cfg = load_config()
    assert cfg.routes["chat"].claude_model == "sonnet" and {r.claude_model for n, r in cfg.routes.items() if n != "chat"} == {"opus"}
    root = Path(__file__).parent.parent
    assert not re.search(r"model: fable", (root / "config.yaml").read_text(encoding="utf-8"))
    assert not [p.name for p in (root / "jarvis").rglob("*.py") if '"fable"' in p.read_text(encoding="utf-8")]


@pytest.mark.parametrize("name,given", [("claude-opus", "claude-opus-5-6"), ("opus", "claude-opus-5-6"), ("sonnet", "claude-sonnet-5-6"), ("claude-fable", "fable"),
                                        ("claude-opus-5-5", "claude-opus-5-5")])
def test_the_short_names_are_the_newest(name, given):
    assert _model(name) == given


def test_only_sonnet_and_up_by_default():
    root = Path(__file__).parent.parent
    models = re.findall(r"model: (haiku|sonnet|opus|fable)\b", (root / "config.yaml").read_text(encoding="utf-8"))
    assert models and "haiku" not in models


def test_web_searches_do_not_run_on_haiku(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_DEFAULT_HAIKU_MODEL", raising=False)
    show = "import json, os; print(json.dumps(os.environ.get('ANTHROPIC_DEFAULT_HAIKU_MODEL')))"
    p = _Process([sys.executable, "-c", show], tmp_path)
    try:
        assert p.lines.get(timeout=20) == "claude-sonnet-5-6"
    finally:
        p.close()


def test_a_cancelled_skill_takes_what_it_started_with_it(claude, tmp_path, monkeypatch):
    made = tmp_path / "made.txt"
    script = f"import time; time.sleep(3); open({str(made)!r}, 'w').write('x')"
    show = f"import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', {script!r}]); print('{{}}', flush=True); p.wait()"
    real = _Process
    monkeypatch.setattr(claude_backend, "_Process", lambda args, cwd, **kw: real([sys.executable, "-c", show], cwd, **kw))
    stop = []
    with pytest.raises(ClaudeError):
        claude.work("x", folder=tmp_path, model="claude-opus", effort="medium", timeout=20, on_start=stop.append, on_message=lambda msg: stop[0]())
    time.sleep(3.5)
    assert not made.exists()
