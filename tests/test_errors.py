"""Failures are said plainly, can be retried, and are never lost from the log."""
import json
import stat
import sys

import pytest

from jarvis import main as jmain
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError, run_codex
from jarvis.config import load_config
from jarvis.convlog import ConversationLog

from test_convlog import Ask, Speaker, lines

CFG = load_config()
Q = "tell me something about the history of rome in detail"


def quiet_brain(ask, tmp_path=None):
    brain = Brain(CFG, ask=ask, actions=None, log=ConversationLog(tmp_path) if tmp_path else None)
    brain.instant_on, brain.cache = False, None
    return brain


@pytest.mark.parametrize("kind,words", [
    ("timeout", "took too long"), ("limit", "usage limit"), ("login", "signed out"),
    ("model", "doesn't seem to include"), ("other", "I got no answer from ChatGPT. I don't know why. I'll wait. Try again in a minute."),
])
def test_each_failure_is_said_plainly(kind, words):
    sp = Speaker()
    jmain.respond(quiet_brain(Ask(CodexError("x", kind))), sp, Q)
    assert words in sp.said[-1]


class FlakyAsk(Ask):
    """Fails the first real answer, then works."""
    def __init__(self):
        super().__init__("Rome was founded, legend says, in 753 BC.")
        self.prompts, self.failed_once = [], False

    def __call__(self, prompt, **kw):
        if "output_schema" not in kw:
            self.prompts.append(prompt)
            if not self.failed_once:
                self.failed_once = True
                raise CodexError("slow", "timeout")
        return super().__call__(prompt, **kw)


def test_try_again_resends_the_failed_request(tmp_path):
    ask = FlakyAsk()
    brain, sp = quiet_brain(ask, tmp_path), Speaker()
    jmain.respond(brain, sp, Q)
    jmain.respond(brain, sp, "Try again, please.")
    assert sp.said[-1].startswith("Rome was founded")
    assert ask.prompts[-1].rstrip().endswith(f"User: {Q}")
    assert lines(tmp_path)[-1]["retry_of"] == Q
    assert brain.failed is None


def test_try_again_with_nothing_failed_is_an_ordinary_request():
    brain = quiet_brain(Ask("Try what, sir?"))
    assert brain.retry("try again") is None


def test_say_that_again_repeats_the_last_answer_without_a_model():
    ask = Ask("Rome was founded in 753 BC.")
    brain, sp = quiet_brain(ask), Speaker()
    jmain.respond(brain, sp, Q)
    ask.answer = RuntimeError("should not be asked")
    jmain.respond(brain, sp, "Sorry, say that again?")
    assert sp.said[-1] == "Rome was founded in 753 BC."


def test_two_errors_in_one_exchange_are_both_logged(tmp_path):
    class Broken(Speaker):
        def say(self, text):
            raise OSError("audio device gone")

    brain = quiet_brain(Ask(CodexError("slow", "timeout")), tmp_path)
    with pytest.raises(OSError):
        jmain.respond(brain, Broken(), Q)
    [rec] = lines(tmp_path)
    assert rec["error"] == "OSError: audio device gone" and rec["earlier_error"].startswith("CodexError")


def test_a_crash_while_starting_is_logged(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.yaml"
    raw = dict(CFG.raw, debug_log={"enabled": True, "folder": str(tmp_path / "logs")})
    cfg_file.write_text(json.dumps(raw))  # JSON is valid YAML
    monkeypatch.setattr(jmain, "find_codex", lambda *_: "codex")
    monkeypatch.setattr(jmain, "_run", lambda *a: (_ for _ in ()).throw(RuntimeError("no microphone")))
    with pytest.raises(RuntimeError):
        jmain.main(["--config", str(cfg_file)])
    [rec] = lines(tmp_path / "logs")
    assert rec["event"] == "crash" and "no microphone" in rec["error"]


LIMITED = r'''#!/usr/bin/env python3
import sys
open(sys.argv[0] + ".calls", "a").write("x")
sys.stderr.write("429 usage limit reached\n"); sys.exit(1)
'''


@pytest.mark.skipif(sys.platform == "win32", reason="fake CLI uses a shebang script")
def test_usage_limit_is_not_retried_at_standard_speed(tmp_path):
    exe = tmp_path / "codex"
    exe.write_text(LIMITED)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    with pytest.raises(CodexError) as e:
        run_codex("hi", model="gpt-6.2-sol", workdir=tmp_path, command=str(exe), service_tier="fast")
    assert e.value.kind == "limit"
    assert (tmp_path / "codex.calls").read_text() == "x"  # one call, not two
