import json
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.actions import Action, ActionRunner, Plan, planner_prompt
from jarvis.actions.pc import ActionError
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud import EventBus, Hud
from jarvis.hud.overlay import Overlay
from jarvis.hud.stage import Stage, _listed, split_card
from jarvis.stream import SpeechStream
from tests.test_screen import FakePC, act, reply, user

CFG = load_config()


def stage(**kw):
    kw.setdefault("window", lambda what: False)
    return Stage(EventBus(), **kw)


@pytest.mark.parametrize("said, panels, answer", [
    ("Show me the weather.", ["weather"], "Here is the weather."),
    ("Jarvis, put the system stats up on the screen", ["system"], "Here are the system vitals."),
    ("open the models panel", ["models"], "Here are the models."),
])
def test_opens_panels_when_asked(said, panels, answer):
    s = stage()
    assert s.command(said) == answer and s.snapshot()["panels"] == panels


def test_closes_focuses_clears_and_recolours():
    s = stage(start=["weather", "log"])
    assert s.command("make the weather bigger") and s.snapshot()["focus"] == "weather"
    assert s.command("hide the log") == "Gone." and s.snapshot()["panels"] == ["weather"]
    assert s.command("make the display gold") and s.snapshot()["colour"] == "gold"
    assert s.command("clear the screen") == "All clear." and s.snapshot()["panels"] == []


@pytest.mark.parametrize("said", [
    "what's the weather", "open spotify", "close chrome", "show me my emails", "close the list", "turn the volume up",
    "make me a list of films", "show me the table", "open the weather app", "hide the body", "go home", "show me a joke"])
def test_leaves_other_requests_alone(said):
    s = stage()
    assert s.command(said) is None and not s.open


def test_panels_the_user_opened_outlast_jarviss_own():
    s = stage()
    s.show("weather")
    for p in ("task", "view", "card", "system"):
        s.show(p, by="jarvis")
    assert "weather" in s.open and "task" not in s.open and len(s.open) == 4
    s.show("log", by="jarvis", seconds=0.05)
    s.show("weather", by="jarvis", seconds=0.05)
    time.sleep(0.2)
    assert "log" not in s.open and "weather" in s.open


def test_steps_are_shown_as_they_happen():
    s = stage()
    seen = []
    s.bus.publish = lambda event, **d: seen.append(json.loads(json.dumps(d["task"])) if d.get("task") else None)

    class PC(FakePC):
        def switch_to(self, what): raise ActionError("It isn't open.")
    r = ActionRunner(PC(), None, settle_seconds=0)
    s.attach(r)
    s.begin("Open Word and switch to Teams")
    r.run(Plan(actions=[Action("open", "Word"), Action("switch_to", "Teams"), Action("open", "Excel")]))
    states = [[x["state"] for x in t["steps"]] for t in seen if t]
    assert states[0] == ["todo"] * 3 and ["doing", "todo", "todo"] in states and ["done", "doing", "todo"] in states
    assert states[-1] == ["done", "failed", "done"] and s.task["state"] == "failed"
    assert s.task["steps"][1]["note"] == "It isn't open." and "task" in s.open
    assert s.task["steps"][1]["next"] == "Open the app first."


def test_one_quick_command_does_not_open_a_panel():
    s = stage()
    r = ActionRunner(FakePC(), None)
    s.attach(r)
    r.run(Plan(actions=[Action("open", "Word")]))
    assert not s.open and s.task["state"] == "done"


class Outlook:
    has_draft = False

    def draft(self, to, subject, body, again=False): self.has_draft = True; return "Shall I send it?"
    def send_draft(self): self.has_draft = False; return "Sent."
    def discard_draft(self): self.has_draft = False
    def open_draft(self): return None
    def shown_draft(self): return None
    def last_sent(self): return None
    def sent_since(self, seconds): return False


@pytest.mark.parametrize("answer, state, step", [("yes", "done", "done"), ("no", "cancelled", "skipped")])
def test_a_draft_is_shown_and_waits_for_a_yes(answer, state, step):
    s = stage()
    r = ActionRunner(FakePC(), Outlook(), real_name="Sam")
    s.attach(r)
    r.run(Plan(actions=[Action("email_draft", to="Omar", subject="Late", text="Ten minutes.\n\nBest,")]))
    assert s.task["state"] == "waiting" and s.task["question"] == "Shall I send it?"
    assert s.card["text"].endswith("Best,\nSam")
    assert s.card["kind"] == "email" and s.card["to"] == "Omar" and {"task", "card"} <= set(s.open)
    r.answer_pending(answer)
    assert (s.task["state"], s.task["steps"][0]["state"], s.task["question"]) == (state, step, "")


def test_the_screen_is_shown_live(tmp_path):
    from PIL import Image
    s = stage()
    u, *_ = user(reply("working", "Finding it", act("click", 320, 90, label="click the search box")), reply("done", "Playing."))
    if isinstance(u, tuple):
        u = u[0]
    capture = u.screen.capture

    def real(path, width):
        out = capture(path, width)
        Image.new("RGB", out[0]).save(path)
        return out
    u.screen.capture = real
    looks = []
    u_runner = ActionRunner(FakePC(), None, screen=u)
    s.attach(u_runner)
    publish = s.bus.publish
    s.bus.publish = lambda event, **d: (looks.append(json.loads(json.dumps(d.get("view")))), publish(event, **d))
    u_runner.run(Plan(actions=[Action("use_screen", text="play it")]))
    marks = [m for v in looks if v for m in v["marks"]]
    assert marks and marks[0]["label"] == "click the search box" and 0 < marks[0]["x"] < 1
    assert s.frame[:2] == b"\xff\xd8" and s.task["steps"][0]["moves"] == ["click the search box"]
    s.hide("view")
    assert s.frame == b"" and s.view is None  # the picture isn't kept


def test_card_block_is_shown_not_spoken():
    raw = "The bus, sir. It's on your display.\n[[screen: To Aqaba]]\n| Way | Price |\n|---|---|\n| Bus | 10. |\n"
    said, card = split_card(raw)
    assert said == "The bus, sir. It's on your display." and card["title"] == "To Aqaba" and card["text"].startswith("| Way")
    assert split_card("Just words.") == ("Just words.", None)
    stream = SpeechStream()
    for i in range(0, len(raw), 3):
        stream.feed(raw[i:i + 3])
    stream.close()
    assert stream.text == said


def test_answers_with_cards_are_put_up_and_remembered():
    from jarvis.cache import ResponseCache
    prompts = []

    def ask(prompt, **kw):
        prompts.append(prompt)
        return "Three things.\n[[screen: Packing]]\n- socks"
    b = Brain(CFG, ask=ask, cache=ResponseCache(None), actions=None)
    assert "[[screen" not in b.build_prompt("hi")  # no HUD, no display rules
    s = stage()
    b.show_on(s)
    d = b.fallback_decision()
    r = b.answer("what should anyone pack for petra", d)
    assert r.text == "Three things." and r.card == {"title": "Packing", "text": "- socks"}
    s.answered("what should anyone pack for petra", r)
    assert "[[screen" in prompts[-1] and "- socks" in b.build_prompt("add a hat")
    assert b.instant("what should anyone pack for petra").card["title"] == "Packing"


def test_planner_only_knows_the_display_when_there_is_one():
    assert "show_card" not in planner_prompt("x", user="sir", name="Jarvis")
    assert "show_card" in planner_prompt("x", user="sir", name="Jarvis", display="Nothing is on the display now.")
    s, r = stage(), ActionRunner(FakePC(), None)
    assert "switched off" in r.run(Plan(actions=[Action("display", "show weather")]))
    s.attach(r)
    r.run(Plan(actions=[Action("display", "show weather"), Action("show_card", subject="Plan", text="- one")]))
    assert list(s.open) == ["weather", "card"] and s.card["title"] == "Plan"
    assert "couldn't" in r.run(Plan(actions=[Action("display", "explode")]))


def test_spoken_lists_are_laid_out_to_read():
    assert _listed("You have 2 emails: from Ana, hello; from Ben, lunch.") == "You have 2 emails.\n\n- From Ana, hello\n- From Ben, lunch"
    assert _listed("Your inbox is clear.") == "Your inbox is clear."


def test_page_can_open_panels_and_fetch_the_picture():
    hud = Hud(CFG, weather=None, port=0)
    url = hud.start(open_window=False)

    def post(body, **headers):
        req = urllib.request.Request(url + "api/stage", data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            return urllib.request.urlopen(req).status
        except urllib.error.HTTPError as e:
            return e.code
    try:
        assert post({"do": "show", "panel": "weather"}) == 200 and "weather" in hud.stage.open
        assert post({"do": "show", "panel": "nope"}) == 400 and post([]) == 400
        assert post({"do": "hide", "panel": "weather"}, Origin="https://evil.example") == 403
        assert json.loads(urllib.request.urlopen(url + "api/info").read())["stage"]["panels"] == ["weather"]
        assert json.loads(urllib.request.urlopen(url + "api/lists").read()) == {"timers": [], "pipelines": [], "events": None, "usage": [], "needs": {"items": [], "sure": False}, "try": None, "centre": None}
        hud.stage.frame = b"\xff\xd8x"
        assert urllib.request.urlopen(url + "api/view.jpg").read() == b"\xff\xd8x"
        for f in ("saira.woff2", "markdown.js", "panels.js", "core.js", "sky.js", "demo.js"):
            assert urllib.request.urlopen(url + f).status == 200
    finally:
        hud.stop()


def test_overlay_gets_messages_and_survives_dying(tmp_path):
    import sys
    out = tmp_path / "got"
    o = Overlay([sys.executable, "-c", f"import sys; open({str(out)!r}, 'w').write(sys.stdin.readline())"])
    o.say("click Send", 0.5, 0.25)
    o._proc.wait(10)
    assert json.loads(out.read_text()) == {"text": "click Send", "x": 0.5, "y": 0.25}
    for _ in range(3):
        o.say("again")  # it has gone: no error
    assert o.available is False
    proc = o._proc
    o.close()
    assert proc.stdin.closed and o._proc is None


def test_typing_that_may_send_waits_on_the_hud_too():
    s, pc = stage(), FakePC()
    r = ActionRunner(pc, None, settle_seconds=0)
    s.attach(r)
    pc.switch_to = lambda what: True
    r.run(Plan(actions=[Action("open", "WhatsApp"), Action("type_text", text="hi"), Action("press_keys", "enter")]))
    assert [x["state"] for x in s.task["steps"]] == ["done", "done", "waiting"] and s.task["yes"] == "yes"
    r.moved_on()  # something else was asked: the question is gone, and so are the buttons
    assert s.task["state"] == "cancelled" and s.task["question"] == ""


def test_the_send_button_works_even_after_the_talk_moved_on():
    s = stage()
    r = ActionRunner(FakePC(), Outlook())
    s.attach(r)
    r.run(Plan(actions=[Action("email_draft", to="Omar", subject="Late", text="Hi")]))
    r.moved_on()
    assert s.task["state"] == "waiting" and r.answer_pending("yes") is None
    assert r.answer_pending(s.task["yes"]) == "Sent." and s.task["state"] == "done"


def test_the_box_that_was_clicked_is_the_one_ticked():
    """The page draws a box for a numbered line too, and counts it."""
    s = stage()
    s.put_up("Two", "1. [ ] Pack\n2. [ ] Lock up\n\n- [ ] socks")
    assert s.tick(1) and "2. [x] Lock up" in s.card["text"] and "- [ ] socks" in s.card["text"]


def test_cards_can_be_gone_back_through_and_ticked():
    s = stage()
    s.put_up("One", "first")
    s.put_up("Two", "```\n- [ ] not a box\n```\n- [ ] socks\n- [x] hat")
    assert (s.snapshot()["card_at"], s.snapshot()["card_count"]) == (1, 2)
    assert s.tick(0) and "- [x] socks" in s.card["text"] and "- [ ] not a box" in s.card["text"]
    assert s.tick(1) and "- [ ] hat" in s.card["text"] and not s.tick(2)
    assert "- [x] socks" in s.about()  # Jarvis knows too
    assert s.command("previous card") == "Here it is." and s.card["title"] == "One"
    assert s.command("go back a card") == "That's as far back as they go."
    assert s.command("show me the next card") == "Here it is." and s.card["title"] == "Two"
    assert s.command("next card") == "That's the newest one."
    s.put_up("One", "first")  # shown again: moved to the end, not kept twice
    assert [c["title"] for c in s.cards] == ["Two", "One"]
    for i in range(20):
        s.put_up(str(i), "x")
    assert len(s.cards) == 12 and s.snapshot()["card_at"] == 11


def test_display_command_right_after_an_email_is_not_a_change_to_it():
    b = Brain(CFG, ask=lambda *a, **k: pytest.fail("asked a model"), actions=ActionRunner(FakePC(), Outlook()))
    b.show_on(stage())
    b.actions.run(Plan(actions=[Action("email_draft", to="Omar", subject="Late", text="Hi")]))
    assert b.instant("make the display violet").text == "Violet it is."
    assert b.instant("send it").text == "Sent." and b.stage.colour == "violet"


@pytest.mark.parametrize("said", ["Stand up", "Jarvis, stand up please", "Show me your human form", "Turn into a person", "Let me see you standing", "Get on your feet", "Show yourself as a figure"])
def test_he_stands_when_asked(said):
    s = stage()
    assert s.snapshot()["form"] == "sphere"
    assert s.command(said) == "On my feet." and s.snapshot()["form"] == "figure" and "standing figure" in s.about()
    assert s.command("stand up") == "I'm on my feet already."


@pytest.mark.parametrize("said", ["Sit down", "Go back to the sphere", "Turn back into the hologram", "Be a ball again", "Bring back the sphere", "Go back to normal", "Stop standing"])
def test_and_goes_back_to_the_hologram(said):
    s = stage()
    s.stand(True)
    assert s.command(said) == "Back to my usual self." and s.snapshot()["form"] == "sphere" and "figure" not in s.about()


@pytest.mark.parametrize("said", ["Sit down", "Go back", "Show me a person", "Show me the human body", "Show me the ball", "Stand by", "Stand down", "Remind me to stand up", "Take the ball", "Switch to the man page"])
def test_other_things_leave_him_as_he_is(said):
    s = stage()
    s.command(said)
    assert s.snapshot()["form"] == "sphere"


def test_each_of_them_stands():
    s, said = stage(), set()
    for who in ("jarvis", "friday", "ultron"):
        s.bus.publish("character", who=who)
        up, again, down = s.command("stand up"), s.command("stand up"), s.command("go back to the sphere")
        assert up != again and s.snapshot()["form"] == "sphere"
        said |= {up, again, down}
    assert len(said) == 9
    s.command("stand up")
    s.bus.publish("character", who="jarvis")  # whoever comes next stands as well
    assert s.snapshot()["form"] == "figure" and s.act("form sphere") == "Back to my usual self."
    with pytest.raises(ValueError):
        s.act("form cube")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_figure_holds_together():
    """Every stroke belongs to a bone, their limbs keep their length however they stand, and what they hold stays clear of them and of the edge."""
    code = """
const F = require(process.argv[1]), out = { fewest: 1e9, most: 0, bad: 0, wide: 0, near: 9 };
for (const who of Object.keys(F.LOOKS)) {
  const d = F.build(who); out.fewest = Math.min(out.fewest, d.length / 16); out.most = Math.max(out.most, d.length / 16);
  for (let i = 0; i < d.length; i += 16) if ([...d.slice(i, i + 16)].some((v) => !Number.isFinite(v)) || d[i + 3] < 0 || d[i + 3] >= 8 || d[i + 7] >= 8) out.bad++;
  for (const way of [{}, { talk: 1 }, { think: 1 }, { show: 1, look: 1 }, { hear: 1, look: -1 }, { talk: 0.5, show: 0.5 }, { act: 0.5, talk: 1 }, { act: 1, bend: 0.6 }]) for (let t = 0; t < 60; t += 0.7) {
    const p = F.pose({ who, talk: 0, think: 0, hear: 0, show: 0, look: 0, kick: 0, time: t, ...way });
    for (let b = 0; b < 8; b++) for (let c = 0; c < 3; c++) { const l = Math.hypot(...p.bones.slice(b * 16 + c * 4, b * 16 + c * 4 + 3)); if (!(Math.abs(l - 1) < 0.02)) out.bad++; }
    out.wide = Math.max(out.wide, Math.hypot(...p.at)); out.near = Math.min(out.near, Math.abs(p.at[0]));
  }
}
console.log(JSON.stringify(out));"""
    figure = Path(__file__).parent.parent / "jarvis/hud/static/figure.js"
    got = json.loads(subprocess.run(["node", "-e", code, str(figure)], capture_output=True, text=True, check=True).stdout)
    assert got["bad"] == 0 and 5000 < got["fewest"] and got["most"] < 40000 and got["wide"] < 1.35 and got["near"] > 0.35, got


def test_a_pause_on_the_screen_is_shown_with_how_to_stop_him():
    said = []
    s = stage(overlay=SimpleNamespace(say=lambda *a, **k: said.append((a[0], k.get("hint", ""))), hide=lambda: None))
    s.watch_screen("look", path="none.png")
    s.watch_screen("wait")
    assert s.view["say"] == said[-1][0] == "Paused while you use the mouse" and "Esc stops me" in said[-1][1]
    s.watch_screen("back")
    assert s.view["say"] == "Carrying on in a moment"
