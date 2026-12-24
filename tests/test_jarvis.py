import json
import os
import stat
import sys
from pathlib import Path

import pytest

from jarvis.brain import Brain, clean_for_speech
from jarvis.codex_backend import CodexError, run_codex
from jarvis.config import load_config
from jarvis.router import choose_route, parse_router_reply

CFG = load_config()


class FakeAsk:
    def __init__(self, router_reply='{"route": "reasoning", "reason": "maths"}', answer="Forty two, sir."):
        self.router_reply, self.answer, self.calls = router_reply, answer, []

    def __call__(self, prompt, **kw):
        self.calls.append((prompt, kw))
        return self.router_reply if "output_schema" in kw else self.answer


def test_config_routes_have_models():
    assert set(CFG.routes) >= {"chat", "coding", "reasoning"}
    assert all(r.model for r in CFG.routes.values())


def test_keyword_forces_route_without_router_call():
    ask = FakeAsk()
    d = choose_route("Jarvis, think hard about my exam timetable", CFG, ask)
    assert d.route == "reasoning" and ask.calls == []


def test_llm_router_is_used_and_parsed():
    ask = FakeAsk(router_reply='{"route": "writing", "reason": "email"}')
    d = choose_route("I need something nice for my landlord, he fixed the boiler on a sunday", CFG, ask)
    assert d.route == "writing"
    _, kw = ask.calls[0]
    assert kw["model"] == CFG.router["model"] and kw["output_schema"]["properties"]["route"]["enum"]


def test_router_failure_falls_back():
    def broken(*a, **k):
        raise CodexError("offline")
    assert choose_route("hello", CFG, broken).route == CFG.router["fallback_route"]


@pytest.mark.parametrize("reply,route", [
    ('{"route":"coding","reason":"x"}', "coding"),
    ('Sure! {"route": "CHAT", "reason": "hi"}', "chat"),
    ("I'd pick reasoning here", "reasoning"),
    ("no idea", None),
])
def test_parse_router_reply(reply, route):
    d = parse_router_reply(reply, CFG)
    assert (d.route if d else None) == route


def test_brain_uses_route_model_and_keeps_history():
    ask = FakeAsk()
    brain = Brain(CFG, ask=ask)
    r = brain.answer("my landlord keeps changing the rent and I am not sure what to do about it")
    assert r.model == CFG.routes["reasoning"].model
    assert ask.calls[-1][1]["effort"] == CFG.routes["reasoning"].effort
    brain.answer("and doubled?")
    assert "changing the rent" in ask.calls[-1][0]


def test_clean_for_speech():
    s = clean_for_speech("## Plan\n- **Buy** milk\n- see [docs](http://x)\n```py\nprint(1)\n```")
    assert "#" not in s and "*" not in s and "http" not in s and "print" not in s
    assert "Buy milk" in s


FAKE_CODEX = r'''#!/usr/bin/env python3
import json, sys
args = sys.argv[1:]
out = args[args.index("--output-last-message") + 1]
prompt = sys.stdin.read()
log = {"args": args, "prompt": prompt}
open(out, "w").write("ANSWER:" + json.dumps(log))
'''


@pytest.mark.skipif(sys.platform == "win32", reason="fake CLI uses a shebang script")
def test_run_codex_builds_expected_command(tmp_path):
    exe = tmp_path / "codex"
    exe.write_text(FAKE_CODEX)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    out = run_codex("hello there", model="gpt-6-luna", effort="low", sandbox="read-only",
                    workdir=tmp_path / "ws", command=str(exe), output_schema={"type": "object"})
    log = json.loads(out.removeprefix("ANSWER:"))
    a = log["args"]
    assert log["prompt"] == "hello there"
    assert a[0] == "exec" and a[a.index("--model") + 1] == "gpt-6-luna"
    assert "model_reasoning_effort=low" in a and a[a.index("--sandbox") + 1] == "read-only"
    assert "--skip-git-repo-check" in a and "--ephemeral" in a and "--output-schema" in a
    assert a[-1] == "-"


@pytest.mark.skipif(sys.platform == "win32", reason="fake CLI uses a shebang script")
def test_run_codex_reports_login_problem(tmp_path):
    exe = tmp_path / "codex"
    exe.write_text("#!/bin/sh\necho 'Not logged in. 401 unauthorized' >&2\nexit 1\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(CodexError, match="codex login"):
        run_codex("hi", model="m", workdir=tmp_path, command=str(exe))


def test_transcriber_falls_back_to_cpu_when_cuda_libraries_missing(monkeypatch):
    import numpy as np
    from jarvis import voice_in

    class Seg:
        text = " hello "

    class GpuModel:
        def transcribe(self, *a, **k):
            def gen():
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
                yield
            return gen(), None

    class CpuModel:
        def transcribe(self, *a, **k):
            return iter([Seg()]), None

    loads = []

    def fake_load(self, device):
        loads.append(device)
        return CpuModel() if device == "cpu" else GpuModel()

    monkeypatch.setattr(voice_in.Transcriber, "_load", fake_load)
    t = voice_in.Transcriber("tiny.en", device="auto")
    assert t(np.zeros(16000, dtype=np.float32)) == "hello"
    assert loads == ["auto", "cpu"] and t.device == "cpu"
