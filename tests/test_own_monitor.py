"""A monitor of Jarvis's own (own_monitor.py, actions/his_monitor.py). What only real Windows can tell is in live_his_monitor.py."""
import json
import threading
from types import SimpleNamespace

import pytest

from jarvis.actions import Action, ActionRunner, Plan, his_monitor, planner_prompt
from jarvis.actions.his_monitor import Borrowed, HisMonitor, NeedsHands
from jarvis.actions.pc import ActionError
from jarvis.actions.screen import BORROW, Stopped
from jarvis.actions.windows import Screen
from jarvis.own_monitor import OwnMonitor
from test_screen import FakePC, FakeScreen, act, reply, user
from test_workspaces import Desk, make

LEFT = Screen("D2", (-1920, -200, 0, 880), (-1920, -200, 0, 840), label="ACER")
MAIN = Screen("D1", (0, 0, 2560, 1440), (0, 0, 2560, 1400), main=True, label="DELL")
TWIN = Screen("D3", (2560, 0, 4480, 1080), (2560, 0, 4480, 1040), label="ACER")


class Aside(FakeScreen):
    """His monitor: 1920 x 1080, to the left of the main one and higher up."""
    how, hands, refused = "You are on a monitor of your own.", False, ""
    origin = LEFT.full[:2]

    def __init__(self, hands=False):
        super().__init__()
        self.hands, self.why, self.over, self.no = hands, "", None, ()

    def capture(self, path, max_width):
        path.write_bytes(b"png")
        return (1600, 900), (1920, 1080)

    def still(self): return self.pointer() if self.hands else None
    def touched(self): return self.why
    def top_window(self): return "A picture on top"
    def finish(self, over=True): self.over = over
    def open(self, what): self.calls.append(("open", what))
    def type_text(self, text): self.calls.append(("type", text))

    def press(self, keys):
        self.calls.append(("press", keys))
        if keys in self.no:
            self.refused = f"press {keys}"
            raise NeedsHands("no")


def own(tmp_path=None, screens=(LEFT, MAIN), said="left"):
    ws = make(tmp_path)[0] if tmp_path else None
    desk = Desk(screens)
    made = []

    def new(screen, hands):
        made.append(Aside(hands))
        return made[-1]
    o = OwnMonitor(desk, FakePC(), file=tmp_path / "own.json" if tmp_path else None, pick=ws._pick if ws else lambda said, now, all: LEFT, make=new)
    o.made = made
    if said:
        o._give(said)
    return o


def jarvis(o, *replies):
    s, model = user(*replies)
    s.own = o
    return ActionRunner(s.pc, None, settle_seconds=0, screen=s), s, model


# ---------- giving him one ----------
@pytest.mark.parametrize("said,which", [
    ("Use my left monitor for your work", "D2"), ("You can have my left screen", "D2"), ("Take the Dell monitor", "D1"), ("Control one monitor and let me use the other one", "D2"),
    ("Do your work on my other monitor while I play", "D2"), ("Make the left screen yours", "D2"), ("My right monitor is yours", "D1"), ("Use the left monitor so I can game", "D2"),
])
def test_given_by_voice(tmp_path, said, which):
    o = own(tmp_path, said=None)
    o.desktop.add("winword.exe", "Essay")
    assert not o.on and "is mine, then" in o.handle(said)
    assert o.screen().name == which
    assert OwnMonitor(o.desktop, None, file=tmp_path / "own.json").screen().name == which  # kept


@pytest.mark.parametrize("said", ["Put Chrome on my left monitor", "Clear my left screen", "Go to my other screen", "Use my mouse and keyboard", "Take the TV", "Control the TV",
                                  "Have the big screen", "Stay on the main monitor", "Turn off my left monitor", "Take a screenshot of my left monitor", "Buy me a second monitor", "Work on my essay"])
def test_not_taken_for_it(tmp_path, said):
    o = own(tmp_path)
    assert o.handle(said) is None and o.on


@pytest.mark.parametrize("said", ["Give me my left monitor back", "Give me back my left monitor", "Stop using your monitor", "You can use both monitors", "Use my mouse again"])
def test_taken_back(tmp_path, said):
    o = own(tmp_path)
    assert "all yours again" in o.handle(said) and not o.on
    assert o.handle(said) is None  # nothing to give back
    assert "don't have one" in o.handle("Which monitor is yours?")


def test_only_one_monitor(tmp_path):
    o = own(tmp_path, screens=(MAIN,), said=None)
    assert "only see one monitor" in o.handle("Use my left monitor for your work") and not o.kept


def test_his_is_unplugged_and_comes_back(tmp_path):
    o = own(tmp_path)
    o.desktop._screens = [MAIN]
    assert not o.on and o.place() is None and "can't see it" in o.handle("which monitor is yours")
    o.desktop._screens = [Screen("D7", LEFT.full, LEFT.work, label="ACER"), MAIN]  # Windows has numbered them again
    assert o.screen().name == "D7"


def test_two_of_a_kind_that_have_changed_places_are_neither_his(tmp_path):
    o = own(tmp_path, screens=(LEFT, MAIN, TWIN))
    assert o.screen().name == "D2"
    o.desktop._screens = [Screen("D3", LEFT.full, LEFT.work, label="ACER"), MAIN, Screen("D2", TWIN.full, TWIN.work, label="ACER")]
    assert o.screen() is None


def test_a_spoiled_file_is_no_monitor(tmp_path):
    for text in ("{", "[]", '{"label": "x"}'):
        (tmp_path / "own.json").write_text(text)
        assert not OwnMonitor(Desk((LEFT, MAIN)), None, file=tmp_path / "own.json").on


# ---------- which jobs are done there ----------
def test_a_job_is_done_there_and_the_mouse_is_left_alone():
    o = own()
    r, s, model = jarvis(o, reply("working", "", act("click", 800, 450), act("type", text="moles"), act("keys", text="enter", label="search")), reply("done", "Found it."))
    assert r.run(Plan("On it.", [Action("use_screen", text="find moles")])).endswith("Found it.")
    his = o.made[0]
    assert [c for c in his.calls if c[0] != "prepare"] == [("click", -960 + 1, -200 + 541, "left", 1), ("type", "moles"), ("press", "enter")]  # a point left of the main monitor
    assert s.screen.calls == [] and s.pc.calls == [] and his.over is True
    assert "a monitor of your own" in model.prompts[0]


def test_what_is_opened_for_it_is_opened_there():
    o = own()
    r, s, model = jarvis(o, reply("done", "Done."))
    r.run(Plan("", [Action("open", "Notion"), Action("search_web", "moles & co"), Action("use_screen", text="write it down")]))
    assert s.pc.calls == [] and "First open Notion, then https://www.google.com/search?q=moles+%26+co. write it down" in model.prompts[0]


@pytest.mark.parametrize("before,job,heard", [
    ([], Action("use_screen", "front", text="click the blue button"), "click the blue button"),
    ([], Action("use_screen", text="fill in the form"), "fill in the form on my screen"),
    ([Action("switch_to", "Discord")], Action("use_screen", text="open the first chat"), "switch to Discord and open the first chat"),
])
def test_what_is_in_front_of_the_user_is_done_where_it_is(before, job, heard, monkeypatch):
    o = own()
    r, s, _ = jarvis(o, reply("done", "Done."))
    monkeypatch.setattr(r.pc, "switch_to", lambda what: what, raising=False)
    r.heard = heard
    r.run(Plan("", [*before, job]))
    assert not o.made and s.screen.calls == [("prepare",)]


def test_it_is_settled_before_a_yes_changes_what_was_heard():
    o = own()
    r, s, _ = jarvis(o, reply("done", "Done."))
    r.heard = "fill in this form on this page"
    settled = r._aside([Action("use_screen", text="fill in the form")])
    r.heard = "yes"
    assert not r._on_his_own(settled[0])


def test_without_one_nothing_changes():
    r, s, model = jarvis(own(said=None), reply("done", "Done."))
    plan = Plan("", [Action("open", "Notion"), Action("use_screen", text="write it down")])
    r.run(plan)
    assert s.pc.calls == [("open", "Notion")] and s.screen.calls == [("prepare",)] and "First open" not in model.prompts[0]
    assert "monitor of your own" not in planner_prompt("x", user="sir", name="Jarvis")
    assert 'target "front"' in planner_prompt("x", user="sir", name="Jarvis", aside=True)


# ---------- asking and stopping ----------
def test_what_sends_still_waits_for_a_yes_and_carries_on_there():
    o = own()
    send = act("click", 5, 5, label="press Send to Mum")
    r, s, _ = jarvis(o, reply("working", "", send), reply("working", "", send), reply("done", "Sent."))
    assert r.run(Plan("", [Action("use_screen", text="message Mum")])).endswith("Shall I go ahead?")
    assert o.made[0].over is False and not [c for c in o.made[0].calls if c[0] == "click"]  # only a pause
    assert r.answer_pending("yes") == "Sent."
    assert len(o.made) == 2 and not o.made[1].hands and o.made[1].over is True and s.screen.calls == []


def test_enter_is_judged_by_the_window_it_goes_to_not_by_the_one_on_top():
    o = own()
    r, s, _ = jarvis(o, reply("working", "", act("keys", text="enter", label="go on")))
    his = Aside()
    his.front_window, his.program = lambda: "WhatsApp", "WhatsApp.exe"
    o.make = lambda screen, hands: his
    assert "Shall I" in r.run(Plan("", [Action("use_screen", text="say hi")])) and ("press", "enter") not in his.calls


def test_he_asks_to_borrow_the_mouse_and_a_yes_lends_it_for_that_job():
    o = own()
    r, s, model = jarvis(o, reply("working", "", act("keys", text="ctrl+s", label="save")), reply("stuck", "I can't save."), reply("done", "Saved."))
    new = o.make

    def fussy(screen, hands):
        his = new(screen, hands)
        his.no = () if hands else ("ctrl+s",)
        return his
    o.make = fussy
    assert r.run(Plan("", [Action("use_screen", text="save it")])).endswith("I can't press ctrl+s on my own monitor without your mouse and keyboard. Shall I borrow them to finish?")
    assert r.answer_pending("yes") == "Saved." and o.made[1].hands and BORROW not in model.prompts[-1]
    r.run(Plan("", [Action("use_screen", text="another job")]))
    assert not o.made[2].hands  # for the one job


@pytest.mark.parametrize("why", ["You've clicked on my monitor, sir, so I've stopped.", "My monitor has changed or gone, sir, so I've stopped."])
def test_the_user_stops_him(why):
    o = own()
    _, s, _ = jarvis(o, reply("working", "", act("click", 5, 5)))
    his = Aside()
    his.why = why
    o.make = lambda screen, hands: his
    r = s.run("x", aside=True)
    assert (r.kind, r.text) == ("stopped", why) and his.over is True and not s.running.is_set()


def test_their_own_mouse_and_esc_do_not():
    o = own()
    _, s, _ = jarvis(o, reply("working", "", act("click", 5, 5)), reply("done", "Done."))
    s.screen.esc = True
    assert s.run("x", aside=True).text == "Done."


def test_it_is_left_tidy_whatever_happens():
    o = own()
    _, s, _ = jarvis(o, "not json")
    with pytest.raises(Exception):
        s.run("x", aside=True)
    assert o.made[0].over is True and not s.running.is_set()


# ---------- the monitor itself, without Windows ----------
class Quiet(HisMonitor):
    """Its real choices, with nothing under them."""
    def __init__(self, desk, pc=None):
        super().__init__(pc or FakePC(), desk, LEFT)
        self.stopping = threading.Event().is_set
        self.foreground = 0

    def _give_back(self, new=0, opening=False): pass
    def _sleep(self): pass
    def _user32(self): return SimpleNamespace(GetForegroundWindow=lambda: self.foreground)

    def _on_mine(self, window):
        l, t, r, b = self.desktop.get(window).rect
        return LEFT.full[0] <= (l + r) // 2 < LEFT.full[2]


class Opens(FakePC):
    def __init__(self, *windows):
        super().__init__()
        self.windows = windows

    def open(self, what):
        for exe, title in self.windows:
            self.desk.add(exe, title)
        return super().open(what)


def quiet(*windows):
    desk, pc = Desk((LEFT, MAIN)), Opens(*windows)
    pc.desk = desk
    game = desk.add("game.exe", "A game", MAIN.full)
    his = Quiet(desk, pc)
    his._users = his.foreground = game.id
    return his, desk


def test_what_he_opens_goes_on_his_monitor():
    his, desk = quiet(("notepad.exe", "Untitled - Notepad"))
    his.open("Notepad")
    assert desk.all[0].rect == LEFT.work and desk.get(1).rect == MAIN.full and not his.moved


def test_a_window_the_user_opens_meanwhile_stays_theirs(monkeypatch):
    his, desk = quiet(("calc.exe", "Calculator"), ("notepad.exe", "Untitled - Notepad"))
    monkeypatch.setattr(his, "_wait", lambda *a, **k: None)
    his.open("Notepad")
    calc = next(w for w in desk.all if w.exe == "calc.exe")
    assert calc.rect == (100, 100, 900, 700)


def test_an_app_of_theirs_is_noted_so_that_it_can_go_back():
    his, desk = quiet()
    w = desk.add("discord.exe", "Discord")
    his.open("Discord")
    assert desk.get(w.id).rect == LEFT.work and [k[0] for k in his.moved] == [w.id] and his.pc.calls == []


def test_what_they_are_using_is_never_taken():
    his, desk = quiet()
    w = desk.add("discord.exe", "Discord")
    his._users = w.id
    with pytest.raises(ActionError, match="has to stay there"):
        his.open("Discord")
    assert desk.get(w.id).rect == (100, 100, 900, 700)


def test_stop_reaches_him_while_something_opens():
    his, _ = quiet()
    his.stopping = lambda: True
    with pytest.raises(Stopped):
        his.open("Slowpoke")


@pytest.mark.parametrize("do", [lambda h: h.click(1, 1, "right"), lambda h: h.drag(1, 1, 2, 2), lambda h: h.press("ctrl+s"), lambda h: h.press("alt+f4"), lambda h: h.press("win+r")])
def test_what_takes_real_hands_is_refused(do):
    his, _ = quiet()
    with pytest.raises(NeedsHands):
        do(his)
    assert his.refused
    for _ in range(4):  # he found another way, so it isn't what stops him later
        with his._step():
            pass
    assert not his.refused


def test_letters_need_a_box():
    his, _ = quiet()
    with pytest.raises(ActionError, match="Click the box"):
        his.type_text("hello")


def test_which_programs_may_come_forward_is_put_back(monkeypatch):
    now = [150_000]
    monkeypatch.setattr(his_monitor, "_lock_now", lambda: now[0])
    monkeypatch.setattr(his_monitor, "_set_lock", lambda v: now.__setitem__(0, v) or True)
    monkeypatch.setattr(his_monitor, "_usual_lock", lambda: 200_000)
    monkeypatch.setattr(his_monitor, "_was", None)
    his_monitor.hold(); his_monitor.hold()
    assert now == [his_monitor.HELD] and his_monitor.let_go() and now == [150_000]
    now[0] = his_monitor.HELD  # left by a Jarvis that was cut short
    monkeypatch.setattr(his_monitor, "_was", None)
    assert his_monitor.let_go() and now == [200_000]


def test_it_is_put_back_even_if_the_rest_fails(monkeypatch):
    let = []
    monkeypatch.setattr(his_monitor, "let_go", lambda wait=True: let.append(1))
    his, _ = quiet()

    def broken():
        raise OSError("gone")
    his._sleep = his._put_back = broken
    his.finish()
    assert let == [1]


def test_borrowed_has_everything_the_other_has():
    import inspect

    for name, method in inspect.getmembers(HisMonitor, inspect.isfunction):
        if name != "__init__":
            assert inspect.signature(getattr(Borrowed, name)).parameters.keys() == inspect.signature(method).parameters.keys(), name


def test_the_display_and_small_window_know_it_is_elsewhere():
    from jarvis.hud import EventBus
    from jarvis.hud.stage import Stage

    said = []
    stage = Stage(EventBus(), overlay=SimpleNamespace(say=said.append, hide=lambda: None, close=lambda: None))
    for aside, shown in ((True, 0), (False, 1)):
        said.clear()
        stage.watch_screen("look", path="none.png", size=(1, 1), window="x", **({"aside": True} if aside else {}))
        assert stage.aside is aside and len(said) == shown


def test_the_file_says_only_which_monitor(tmp_path):
    own(tmp_path)
    assert set(json.loads((tmp_path / "own.json").read_text())) == {"name", "label", "at", "said"}
