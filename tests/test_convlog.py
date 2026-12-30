import json
from datetime import date

import pytest

from jarvis import main as jmain
from jarvis.brain import Brain
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.convlog import MAX_FIELD_CHARS, ConversationLog, NullLog, make_log

from test_actions import runner

CFG = load_config()


class Speaker:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


class Ask:
    """Router says chat; the answer is fixed, or an exception to raise."""
    def __init__(self, answer="Forty two, sir."):
        self.answer = answer

    def __call__(self, prompt, **kw):
        if "output_schema" in kw and '"actions"' not in prompt:
            return '{"route": "chat", "reason": "small talk"}'
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def lines(folder):
    out = []
    for _, _, p in ConversationLog(folder)._files():  # oldest first, parts in order
        out += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()]
    return out


def brain_with_log(tmp_path, ask=None, actions=None):
    log = ConversationLog(tmp_path)
    return Brain(CFG, ask=ask or Ask(), actions=actions, log=log), log


def test_off_unless_enabled(tmp_path):
    cfg = load_config()
    cfg.raw["debug_log"] = {"enabled": False, "folder": str(tmp_path)}
    assert isinstance(make_log(cfg), NullLog)
    cfg.raw["debug_log"] = {"enabled": True, "folder": str(tmp_path / "logs")}
    log = make_log(cfg)
    log.write("hello", x=1)
    assert lines(tmp_path / "logs")[0]["x"] == 1


def test_model_exchange_is_logged_with_route_reply_and_timings(tmp_path):
    brain, _ = brain_with_log(tmp_path)
    brain.instant_on = False
    brain.cache = None
    jmain.respond(brain, Speaker(), "tell me something about the history of rome in detail")
    [rec] = lines(tmp_path)
    assert rec["event"] == "exchange" and rec["source"] == "voice"
    assert rec["text"].startswith("tell me something")
    assert rec["route"] == "chat" and rec["model"] == CFG.routes["chat"].model and rec["reason"]
    assert rec["reply"] == "Forty two, sir."
    assert {"route_s", "answer_s", "reply_s", "total_s"} <= set(rec)
    assert "error" not in rec


def test_instant_answers_are_marked_local(tmp_path):
    brain, _ = brain_with_log(tmp_path)
    jmain.respond(brain, Speaker(), "what time is it", source="typed")
    [rec] = lines(tmp_path)
    assert rec["local"] == "instant_answer" and rec["model"] == "instant" and rec["source"] == "typed"


def test_quick_pc_commands_log_their_steps(tmp_path):
    brain, _ = brain_with_log(tmp_path, actions=runner())
    jmain.respond(brain, Speaker(), "open spotify")
    [rec] = lines(tmp_path)
    assert rec["local"] == "quick_command"
    assert rec["steps"][0]["tool"] == "open" and rec["steps"][0]["result"]


def test_model_planned_actions_log_the_plan(tmp_path):
    plan = '{"say": "Done.", "actions": [{"tool": "volume", "target": "up"}]}'

    class PlanAsk(Ask):
        def __call__(self, prompt, **kw):
            return plan if '"actions"' in json.dumps(kw.get("output_schema", "")) else \
                '{"route": "pc", "reason": "pc thing"}'
    brain, _ = brain_with_log(tmp_path, ask=PlanAsk(), actions=runner())
    from jarvis.router import Decision
    reply = brain.answer("make it a bit louder please", Decision("pc", "pc thing"))
    assert reply.details["plan"] == plan and reply.details["steps"][0]["tool"] == "volume"


def test_errors_are_logged_with_traceback_and_spoken(tmp_path):
    brain, _ = brain_with_log(tmp_path, ask=Ask(CodexError("usage limit reached")))
    brain.instant_on = False
    brain.cache = None
    sp = Speaker()
    jmain.respond(brain, sp, "tell me something about the history of rome in detail")
    [rec] = lines(tmp_path)
    assert "usage limit" in rec["error"] and "Traceback" in rec["traceback"]
    assert sp.said[-1] == "I got no answer from ChatGPT. I don't know why. I'll wait. Try again in a minute."


def test_unexpected_bugs_are_logged_not_silent(tmp_path):
    brain, _ = brain_with_log(tmp_path, ask=Ask(ValueError("boom")))
    brain.instant_on = False
    brain.cache = None
    sp = Speaker()
    jmain.respond(brain, sp, "tell me something about the history of rome in detail")
    [rec] = lines(tmp_path)
    assert rec["error"] == "ValueError: boom" and "ValueError" in rec["traceback"]
    assert sp.said[-1] == "I don't know why. I'll wait. Check what finished before asking again."


def test_a_new_part_starts_past_the_size_limit(tmp_path):
    log = ConversationLog(tmp_path, max_file_mb=0.001, today=lambda: date(2026, 12, 21))
    for i in range(20):
        log.write("x", text="a" * 200, i=i)
    names = sorted(p.name for p in tmp_path.iterdir())
    assert "jarvis-2026-12-21.jsonl" in names and "jarvis-2026-12-21.2.jsonl" in names
    assert all(p.stat().st_size <= 1100 for p in tmp_path.iterdir())
    assert [r["i"] for r in lines(tmp_path)] == list(range(20))


def test_old_days_are_deleted(tmp_path):
    for d in ("2026-12-01", "2026-12-07", "2026-12-08", "2026-12-20"):
        (tmp_path / f"jarvis-{d}.jsonl").write_text("{}\n")
    (tmp_path / "notes.txt").write_text("not mine")
    log = ConversationLog(tmp_path, keep_days=14, today=lambda: date(2026, 12, 21))
    log.write("x")
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["jarvis-2026-12-08.jsonl", "jarvis-2026-12-20.jsonl", "jarvis-2026-12-21.jsonl", "notes.txt"]


def test_folder_is_kept_under_the_total_cap(tmp_path):
    for d in ("2026-12-18", "2026-12-19", "2026-12-20"):
        (tmp_path / f"jarvis-{d}.jsonl").write_text("x" * 600_000)
    log = ConversationLog(tmp_path, max_total_mb=1.0, today=lambda: date(2026, 12, 21))
    log.write("x")
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == ["jarvis-2026-12-20.jsonl", "jarvis-2026-12-21.jsonl"]


def test_huge_fields_are_trimmed(tmp_path):
    log = ConversationLog(tmp_path)
    log.write("x", reply="z" * (MAX_FIELD_CHARS + 50))
    assert lines(tmp_path)[0]["reply"].endswith("[50 more characters]")


def test_an_unwritable_log_never_breaks_jarvis(tmp_path):
    blocker = tmp_path / "logs"
    blocker.write_text("a file where the folder should be")
    log = ConversationLog(blocker)
    log.write("x")  # no exception
    brain = Brain(CFG, ask=Ask(), actions=None, log=log)
    jmain.respond(brain, Speaker(), "what time is it")


def test_no_audio_or_bytes_fields_are_written_by_main():
    src = open(jmain.__file__, encoding="utf-8").read()
    for call in [l for l in src.splitlines() if "log.write(" in l or "log.error(" in l]:
        assert "audio" not in call


@pytest.mark.parametrize("ended, code", [(False, 5), (False, None), (True, 5)])
def test_next_start_notes_an_unfinished_session_across_parts(tmp_path, ended, code):
    from jarvis.convlog import previous_session

    old = ConversationLog(tmp_path, max_file_mb=0)
    old.write("session_start")
    old.write("exchange", text="private")
    if ended:
        old.write("session_end", forced=True)
    new = ConversationLog(tmp_path)
    new.write("loading")
    previous_session(new, {"at": 2000000000, "code": code})
    notices = [r for r in lines(tmp_path) if r["event"] == "missing_session_end"]
    if ended:
        assert notices == []
    else:
        [notice] = notices
        assert notice["previous_session"] == old.session and notice["session"] == new.session
        assert notice.get("code") == code and "private" not in str(notice)


def test_an_old_exit_code_is_not_blame_for_a_later_power_cut(tmp_path):
    from jarvis.convlog import previous_session

    old = ConversationLog(tmp_path)
    old.write("session_start")
    (tmp_path / "last-exit.json").write_text('{"at": 1, "code": 5}')
    previous_session(ConversationLog(tmp_path), {})
    notice = lines(tmp_path)[-1]
    assert notice["event"] == "missing_session_end" and "code" not in notice
