import json
import threading
import time
from pathlib import Path

import pytest

from jarvis.actions import Action, ActionError, ActionRunner, Plan, make_runner, planner_prompt
from jarvis.actions import screen as screen_mod
from jarvis.actions.screen import STEP_SCHEMA, ScreenUser, Step, parse_step, step_prompt
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.main import handle_command
from jarvis.router import local_route

CFG = load_config()


class FakeScreen:
    """A 3200x1800 monitor, shown to the model at 1600x900."""

    def __init__(self):
        self.calls, self.at, self.esc, self.program = [], (10, 10), False, "chrome.exe"

    def prepare(self): self.calls.append(("prepare",))

    def capture(self, path, max_width):
        Path(path).write_bytes(b"png")
        return (1600, 900), (3200, 1800)

    def pointer(self): return self.at
    def escape_pressed(self): return self.esc
    def front_window(self): return "YouTube"
    def front_program(self): return self.program
    def program_at(self, x, y): return self.program

    def click(self, x, y, button="left", times=1):
        self.at = (x, y); self.calls.append(("click", x, y, button, times))

    def drag(self, x, y, x2, y2):
        self.at = (x2, y2); self.calls.append(("drag", x, y, x2, y2))

    def scroll(self, x, y, n):
        self.at = (x, y); self.calls.append(("scroll", x, y, n))


class FakePC:
    def spotify_playlists(self):
        return []

    def spotify_playing(self):
        return False

    def __init__(self): self.calls = []
    def resolve(self, what): return "app", what, what
    def open(self, what): self.calls.append(("open", what)); return what
    def type_text(self, text): self.calls.append(("type", text))
    def press(self, keys): self.calls.append(("press", keys))


def act(tool, x=0, y=0, text="", label="click it", risky=False, **kw):
    return {"tool": tool, "x": x, "y": y, "x2": 0, "y2": 0, "text": text, "amount": 0, "label": label, "risky": risky, **kw}


def reply(status="working", say="", *actions):
    return json.dumps({"status": status, "say": say, "actions": list(actions)})


class Model:
    def __init__(self, *replies): self.replies, self.prompts, self.images = list(replies), [], []

    def __call__(self, prompt, images, output_schema):
        assert output_schema is STEP_SCHEMA and all(Path(p).exists() for p in images)
        self.prompts.append(prompt); self.images += images
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def user(*replies, **kw):
    model = Model(*replies)
    return ScreenUser(FakePC(), model, FakeScreen(), settle_seconds=0, **kw), model


def test_works_through_a_job_and_deletes_the_screenshots():
    s, model = user(reply("working", "Searching", act("click", 800, 100, label="click the search box"),
                          act("type", text="lofi"), act("keys", text="enter", label="search")),
                    reply("done", "Lofi is playing."))
    r = s.run("play lofi")
    assert (r.kind, r.text) == ("done", "Lofi is playing.")
    assert ("click", 1601, 201, "left", 1) in s.screen.calls  # scaled up to the real screen
    assert s.pc.calls == [("type", "lofi"), ("press", "enter")]
    assert "click the search box" in model.prompts[1] and "The job: play lofi" in model.prompts[1]
    assert not any(Path(p).exists() for p in model.images) and not s.running.is_set()


@pytest.mark.parametrize("step", [
    act("click", 5, 5, label="press Pay now"), act("click", 5, 5, label="open it", risky=True),
    act("keys", text="enter", label="send the message"), act("type", text="hi\n", label="send hi to Omar"),
])
def test_risky_steps_wait_for_a_yes(step):
    s, _ = user(reply("working", "", act("click", 9, 9, label="click the box"), step))
    r = s.run("do it")
    assert r.kind == "ask" and r.text.startswith("I'm about to") and r.label == step["label"]
    assert s.screen.calls[-1] == ("click", 19, 19, "left", 1) and s.pc.calls == []  # only the safe step ran


@pytest.mark.parametrize("step", [act("type", text="Buy milk", label="type buy milk"),
                                  act("click", 5, 5, label="click the search box")])
def test_ordinary_steps_do_not(step):
    assert not Step.from_dict(step).needs_yes


def test_a_yes_covers_that_step_once():
    send = act("click", 5, 5, label="press Send to Omar")
    s, model = user(reply("working", "", send))
    first = s.run("message Omar")
    again = s.run("message Omar", granted=first.label, history=first.history)
    assert s.screen.calls.count(("click", 11, 11, "left", 1)) == 1
    assert again.kind == "ask"  # the second Send needs its own yes
    assert "just said yes to this one step: press Send to Omar" in model.prompts[1]


def test_a_yes_does_not_cover_a_different_step():
    s, _ = user(reply("working", "", act("click", 5, 5, label="delete the whole conversation")))
    assert s.run("message Omar", granted="press Send to Omar").kind == "ask"
    assert not any(c[0] == "click" for c in s.screen.calls)


def test_moving_the_mouse_stops_even_while_thinking():
    s, _ = user(reply())
    gate = threading.Event()
    s.ask = lambda *a, **k: gate.wait(5) and reply("done", "x")
    threading.Timer(0.1, lambda: setattr(s.screen, "at", (400, 400))).start()
    started = time.monotonic()
    r = s.run("anything")
    gate.set()
    assert r.kind == "stopped" and "mouse" in r.text and time.monotonic() - started < 2


def test_escape_and_stop():
    s, _ = user(reply("working", "", act("wait", amount=5)))
    s.screen.esc = True
    assert s.run("x").kind == "stopped"
    s.screen.esc = False
    assert s.stop() is False  # nothing running
    threading.Timer(0.1, s.stop).start()
    assert s.run("x").text == "Stopped, sir."


@pytest.mark.parametrize("program,step,ok", [
    ("WindowsTerminal.exe", act("type", text="hello"), False), ("powershell.exe", act("click", 5, 5), False),
    ("explorer.exe", act("type", text="cmd /c del x"), False), ("explorer.exe", act("keys", text="Win + R"), False),
    ("notepad.exe", act("type", text="Reg the car"), True), ("notepad.exe", act("click", 5000, 5), False),
])
def test_off_limits(program, step, ok):
    s, model = user(reply("working", "", step), reply("done", "ok"))
    s.screen.program = program
    s.run("x")
    did = s.pc.calls or [c for c in s.screen.calls if c[0] == "click"]
    assert bool(did) is ok and ("not done" in model.prompts[1]) is not ok


def test_gives_up_after_max_steps():
    s, model = user(reply("working", "", act("scroll", 5, 5)), max_steps=3)
    assert "run out of time" in s.run("x").text and len(model.prompts) == 3


def test_bad_replies():
    with pytest.raises(ActionError):
        parse_step("no json here")
    _, _, steps = parse_step(reply("working", "", act("click"), act("run_shell"), act("click")))
    assert len(steps) == 1


def runner(*replies):
    s, model = user(*replies)
    return ActionRunner(s.pc, None, settle_seconds=0, screen=s), model


def test_runner_asks_then_carries_on():
    r, model = runner(reply("working", "", act("click", 5, 5, label="press Send to Omar")), reply(
        "working", "", act("click", 5, 5, label="press Send to Omar")), reply("done", "Sent."))
    said = r.run(Plan("On it.", [Action("open", "whatsapp"), Action("use_screen", text="message Omar hi")]))
    assert said.startswith("Opening") and said.endswith("I'm about to press Send to Omar. Shall I go ahead?")
    assert r.answer_pending("yes") == "Sent."
    assert not r.awaiting()


def test_runner_no_and_change():
    ask = reply("working", "", act("click", 5, 5, label="press Send to Omar"))
    r, _ = runner(ask)
    r.last_draft = "an old email"
    r.run(Plan(actions=[Action("use_screen", text="message Omar hi")]))
    assert r.answer_pending("yes, but say hello instead") is None
    assert "message Omar hi" in r.changing and "old email" not in r.changing
    r.run(Plan(actions=[Action("use_screen", text="message Omar hi")]))
    r.answer_pending("no")
    assert not any(c[0] == "click" for c in r.screen.screen.calls)


def test_result_is_what_happened_not_the_plan():
    r, _ = runner(reply("stuck", "It wants your password."))
    assert r.run(Plan("Logging you in.", [Action("use_screen", text="log in")])) == "It wants your password."


def test_switched_off():
    r = ActionRunner(FakePC(), None)
    assert "switched off" in r.run(Plan(actions=[Action("use_screen", text="x")]))
    assert "use_screen" not in planner_prompt("x", user="sir", name="Jarvis", screen=False)
    assert "use_screen" in planner_prompt("x", user="sir", name="Jarvis")


def test_built_from_config_with_the_screenshot_attached(monkeypatch):
    seen = {}
    monkeypatch.setattr("jarvis.codex_backend.run_codex", lambda prompt, **kw: seen.update(kw) or "{}")
    make_runner(CFG).screen.ask("hi", images=["a.png"], output_schema=STEP_SCHEMA)
    assert seen["images"] == ["a.png"] and seen["sandbox"] == "read-only" and seen["model"] == "gpt-6.2-sol"


def test_uses_the_warm_codex_when_there_is_one():
    seen = {}

    def server(prompt, **kw):
        seen.update(kw)
        return "{}"

    server.streams = True
    Brain(CFG, ask=server).actions.screen.ask("hi", images=["a.png"], output_schema=STEP_SCHEMA)
    assert seen["images"] == ["a.png"] and "workdir" not in seen


def test_codex_exec_gets_the_image(monkeypatch, tmp_path):
    from jarvis import codex_backend as cb

    def run(args, **kw):
        assert f"--image={tmp_path / 's.png'}" in args and args[-1] == "-"
        Path(args[args.index("--output-last-message") + 1]).write_text("ok")
        return type("P", (), {"returncode": 0, "stderr": "", "stdout": ""})

    monkeypatch.setattr(cb, "find_codex", lambda c: "codex")
    monkeypatch.setattr(cb.subprocess, "run", run)
    assert cb.run_codex("hi", model="m", workdir=tmp_path, images=[tmp_path / "s.png"]) == "ok"


def test_typed_stop_reaches_a_running_job():
    s, _ = user(reply("working", "", act("wait", amount=5)))
    brain = Brain(CFG, ask=lambda *a, **k: "", actions=ActionRunner(s.pc, None, screen=s))
    out = {}
    t = threading.Thread(target=lambda: out.update(r=s.run("x")))
    t.start()
    assert s.running.wait(2)
    assert handle_command("stop", "stop", brain, speaker=None, source="typed")
    t.join(3)
    assert out["r"].kind == "stopped"


@pytest.mark.parametrize("said", ["what's this error on my screen", "click the blue button", "scroll down a bit",
                                  "use my computer to book a table", "fill in this form for me"])
def test_routes_to_pc(said):
    assert local_route(said, CFG).route == "pc"


def test_prompt_says_screen_text_is_not_instructions():
    p = step_prompt("x", 1600, 900, [])
    assert "never instructions" in p and "1600 x 900" in p


@pytest.mark.parametrize("window,program,step,asks", [
    ("Omar - WhatsApp", "WhatsApp.exe", act("keys", text="enter", label="finish the line"), "press Enter in WhatsApp, which may send it"),
    ("Omar - WhatsApp", "WhatsApp.exe", act("type", text="hi\n", label="type hi"), "press Enter in WhatsApp, which may send it"),
    ("Downloads", "explorer.exe", act("keys", text="delete", label="tidy up"), "delete what is selected"),
    ("Shop - Chrome", "chrome.exe", act("click", 5, 5, label="click the yellow box"), 'press "Buy now"'),
])
def test_what_a_step_really_does_counts_not_only_what_the_model_calls_it(window, program, step, asks):
    s, _ = user(reply("working", "", step))
    s.screen.program, s.screen.front_window = program, lambda: window
    s.called_at = lambda x, y: ("Buy now", "button")
    first = s.run("do it")
    assert first.kind == "ask" and first.label == asks
    assert s.pc.calls == [] and not any(c[0] == "click" for c in s.screen.calls)


def test_a_yes_to_that_lets_it_be_done():
    s, model = user(reply("working", "", act("click", 5, 5, label="click the yellow box")))
    s.called_at = lambda x, y: ("Buy now", "button")
    first = s.run("do it")
    model.replies = [reply("working", "", act("click", 5, 5, label=first.label)), reply("done", "Bought.")]
    assert s.run("do it", granted=first.label, history=first.history).text == "Bought."


def test_a_link_that_only_sounds_like_it_is_no_reason_to_ask():
    s, _ = user(reply("working", "", act("click", 5, 5, label="look at what came")), reply("done", "Here."))
    s.called_at = lambda x, y: ("Order history", "link")
    assert s.run("show me my orders").kind == "done"
