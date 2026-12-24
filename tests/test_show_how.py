""" "Show me how to ...": the right thing is circled or nothing is, and the next step comes when this one is done."""
import copy
import json
import sys
import time
import types

import pytest
from PIL import Image, ImageDraw

from jarvis import show_how
from jarvis.actions import ActionError
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud.overlay import Overlay, beside, outline
from jarvis.show_how import Look, ShowHow, _name, starts

FILE, EXPORT = (20, 10, 80, 40), (20, 100, 160, 130)


def drawn(*buttons, back="white"):
    img = Image.new("RGB", (1600, 900), back)
    for i, b in enumerate(buttons):
        ImageDraw.Draw(img).rectangle(b, fill=(30 + 40 * i, 60, 120))
    return img


class Screen:
    """A monitor to the right of the main one, twice as fine as the picture the model gets."""

    rect = (1600, 0, 3200, 900)

    def __init__(self, *buttons):
        self.img, self.names, self.program, self.at, self.click, self.enter = drawn(*buttons), {}, "app.exe", (2500, 800), None, False

    def front(self): return "Report", self.program
    def photo(self): return Look(self.img, self.rect, self.program, "Report")
    photo_aside = photo
    def pointer(self): return self.at
    def thing_at(self, x, y): return next(((n, b) for n, b in self.names.items() if b[0] <= x <= b[2] and b[1] <= y <= b[3]), None)

    def pressed(self):
        at, self.click = self.click, None
        return at

    def entered(self):
        was, self.enter = self.enter, False
        return was


def there(box):
    """A box of the picture, on the second monitor."""
    return box[0] + 1600, box[1], box[2] + 1600, box[3]


class Rings:
    def __init__(self): self.up, self.seen = None, []
    def point(self, box, text=""):
        self.up = (box, text)
        self.seen.append(self.up)
    def unpoint(self): self.up = None


def plan(status, say="", target="", box=(0, 0, 0, 0), does="click", sure=True, alike=False):
    return json.dumps({"status": status, "say": say, "target": target, "does": does, "sure": sure, "alike": alike,
                       **dict(zip(("left", "top", "right", "bottom"), box))})


def close(right, sees="Export"):
    return json.dumps({"sees": sees, "right": right})


class Model:
    def __init__(self, *replies): self.replies, self.prompts = list(replies), []

    def __call__(self, prompt, images=(), output_schema=None):
        assert Image.open(images[0]).width > 100
        self.prompts.append(prompt)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def make(screen, *replies):
    model, rings, said = Model(*replies), Rings(), []
    s = ShowHow(model, eyes=screen, overlay=rings, every=0.02)
    s.say = said.append
    return s, model, rings, said


def until(what, seconds=4):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(0.01)
    return what()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(show_how, "STEADY", 0.15)
    monkeypatch.setattr(show_how, "AWAY", 0.8)


STEP1 = plan("point", "Click File, at the top left.", "File", FILE)
STEP2 = plan("point", "Now click Export.", "Export", EXPORT)


# ---------- asking ----------
@pytest.mark.parametrize("said", [
    "Show me how to turn on dark mode", "Hey Jarvis, show me where to click to export this", "where do I click", "how do I change my wallpaper? Can you show me",
    "show me how to freeze the top row in Excel", "point to the save button", "circle the export button", "which button do I press to submit", "where's the settings menu"])
def test_asking_to_be_shown(said):
    assert starts(said)


@pytest.mark.parametrize("said", [
    "show me how the water cycle works", "show me how to solve this equation", "show me how to tie a tie", "show me my week", "click the export button", "open the settings menu",
    "where is my physics IA", "show me the weather panel", "how do I export this", "what do I click here", "show me how to add fractions", "where is the nearest pharmacy"])
def test_other_requests(said):
    assert not starts(said)


# ---------- from one step to the next ----------
def test_circles_each_button_and_waits_for_the_click():
    screen = Screen(FILE)
    screen.names = {"File": there((18, 8, 82, 42))}
    s, model, rings, said = make(screen, STEP1, STEP2, close("yes"), plan("done", "That's it exported."))
    assert s.begin("show me how to export this") == "Click File, at the top left."
    assert rings.up == (there((18, 8, 82, 42)), "Click File, at the top left.")  # it fits the button as Windows describes it
    assert len(model.prompts) == 1  # and that needed no second look
    time.sleep(0.2)
    assert not said and len(model.prompts) == 1  # nothing until it is clicked

    screen.img = drawn(FILE, EXPORT)
    screen.click = (1650, 25)
    assert until(lambda: said == ["Now click Export."]) and rings.up[0] == there(EXPORT)
    assert "They clicked “File”" in model.prompts[1]
    screen.click = (1700, 110)
    assert until(lambda: len(said) == 2) and said[-1] == "That's it exported."
    assert rings.up is None and not s.on


def test_a_click_somewhere_else_does_not_move_it_on():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, model, rings, said = make(screen, STEP1)
    s.begin("show me")
    screen.click = (2600, 700)
    time.sleep(0.3)
    assert rings.up and len(model.prompts) == 1
    s.close()


def test_a_box_to_type_in_waits_for_enter():
    screen = Screen(FILE)
    screen.names = {"Search": there(FILE)}
    s, model, rings, said = make(screen, plan("point", "Type dark mode and press Enter.", "Search", FILE, does="type"), plan("done", "There."))
    s.begin("show me")
    screen.click = (1650, 25)
    time.sleep(0.2)
    assert rings.up and len(model.prompts) == 1  # clicking in it is only the start
    screen.enter = True
    assert until(lambda: said == ["There."])


def test_a_step_with_nothing_to_circle_waits_for_the_screen_to_change():
    screen = Screen(FILE)
    s, model, rings, said = make(screen, plan("act", "Press the Windows key."), plan("done", "Good."))
    assert s.begin("show me") == "Press the Windows key." and rings.up == (None, "Press the Windows key.")
    time.sleep(0.2)
    assert not said
    screen.img = drawn((0, 0, 900, 900))
    assert until(lambda: said == ["Good."])


# ---------- never the wrong button with confidence ----------
def test_without_a_name_from_the_screen_he_looks_twice():
    s, model, rings, _ = make(Screen(FILE), STEP1, close("yes", "File"))
    s.begin("show me")
    assert rings.up[0] == there(FILE) and "close-up" in model.prompts[1]
    s.close()


@pytest.mark.parametrize("extra", [{"alike": True}, {"sure": False}])
def test_a_matching_name_is_not_enough_when_two_look_the_same(extra):
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, model, rings, _ = make(screen, plan("point", "Click File.", "File", FILE, **extra), close("yes", "File"))
    s.begin("show me")
    assert len(model.prompts) == 2 and rings.up
    s.close()


def test_the_second_look_sees_the_whole_row_when_two_look_the_same():
    """Only the words at the start of the row, or over it, tell one “Off” from the next."""
    look, box = Screen(FILE).photo(), there((1500, 400, 1560, 430))
    near, row = show_how._close_up(look, box), show_how._close_up(look, box, row=True)
    assert row.width == 1600 and row.height == 540 and near.width < 1300
    s, _, rings, _ = make(Screen(FILE), *[plan("point", "Click Off.", "Off", FILE, alike=True), close("unsure")] * 2)
    assert "more than one Off" in s.begin("show me how to turn on night light") and all(b is None for b, _ in rings.seen)
    s.close()


def test_the_wrong_spot_is_found_out_and_put_right():
    s, model, rings, _ = make(Screen(FILE, EXPORT), plan("point", "Click Export.", "Export", FILE), close("no", "a button that says File"), STEP2, close("yes"))
    s.begin("show me how to export this")
    assert "a button that says File" in model.prompts[2]
    assert [r[0] for r in rings.seen] == [there(EXPORT)]  # the wrong one was never circled
    s.close()


@pytest.mark.parametrize("answer", ["no", "unsure"])
def test_still_not_sure_says_so_and_circles_nothing(answer):
    s, model, rings, _ = make(Screen(FILE), STEP2, close(answer), STEP2, close(answer))
    said = s.begin("show me how to export this")
    assert "not certain" in said and "Export" in said and all(box is None for box, _ in rings.seen)
    assert s.on and s.log[-1] == {"status": "unsure", "target": "Export", "sure": False}
    s.close()


def test_the_model_can_say_it_is_not_sure():
    s, _, rings, _ = make(Screen(FILE), plan("unsure", "I can't tell which of those icons is share."))
    assert s.begin("show me") == "I can't tell which of those icons is share." and rings.up[0] is None
    s.close()


@pytest.mark.parametrize("box", [(0, 0, 0, 0), (100, 100, 90, 120), (1500, 10, 1700, 40), (0, 0, 1600, 900)])
def test_a_box_that_makes_no_sense_is_not_drawn(box):
    s, _, rings, _ = make(Screen(FILE), plan("point", "Click it.", "Save", box))
    assert "not certain" in s.begin("show me") and rings.up[0] is None
    s.close()


def test_a_screen_that_moved_while_he_was_thinking_is_looked_at_again():
    screen = Screen(FILE)
    s, model, rings, _ = make(screen)

    def ask(prompt, images=(), output_schema=None):
        model.prompts.append(prompt)
        if len(model.prompts) == 1:
            screen.img = drawn(EXPORT)
            return STEP1
        return [close("yes"), STEP2, close("yes")][len(model.prompts) - 2]
    s.ask = ask
    assert s.begin("show me") == "Now click Export." and [r[0] for r in rings.seen] == [there(EXPORT)]
    s.close()


def test_the_circle_goes_when_something_covers_it_and_comes_back():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, model, rings, said = make(screen, STEP1)
    s.begin("show me")
    before, screen.img, screen.program = screen.img, drawn(back="black"), "whatsapp.exe"
    assert until(lambda: rings.up is None)
    screen.img, screen.program = before, "app.exe"
    assert until(lambda: rings.up) and len(model.prompts) == 1 and not said  # with no model, and no words
    s.close()


def test_a_scrolled_page_is_looked_at_again():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE), "Export": there(EXPORT)}
    s, model, rings, said = make(screen, STEP1, STEP2)
    s.begin("show me")
    screen.img = drawn(EXPORT)
    assert until(lambda: said == ["Now click Export."]) and rings.up[0] == there(EXPORT)
    s.close()


def test_silent_while_they_do_something_else():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, model, rings, said = make(screen, STEP1, plan("aside"))
    s.begin("show me")
    screen.img, screen.program = drawn(back="black"), "whatsapp.exe"
    assert until(lambda: len(model.prompts) == 2)
    time.sleep(0.2)
    assert s.on and not said and rings.up is None
    s.close()


def test_the_mouse_over_it_is_no_reason_to_take_it_away():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, _, rings, _ = make(screen, STEP1)
    s.begin("show me")
    screen.at, screen.img = (1650, 25), drawn((20, 10, 80, 40), back="white")
    ImageDraw.Draw(screen.img).rectangle(FILE, fill="yellow")  # it lights up
    time.sleep(0.2)
    assert rings.up
    s.close()


# ---------- what the user says meanwhile ----------
def test_wrong_lost_and_next():
    screen = Screen(FILE, EXPORT)
    screen.names = {"File": there(FILE), "Export": there(EXPORT)}
    s, model, rings, _ = make(screen, STEP1, STEP2, STEP2, plan("done", "All done."))
    s.begin("show me")
    assert s.wants("That's the wrong one") and s.wants("I can't find it") and s.wants("okay, next") and not s.wants("open Spotify") and not s.wants("what does that button do")
    assert s.carry_on("that's the wrong one") == "Now click Export." and "was wrong" in model.prompts[1]
    s.carry_on("I can't see it")
    assert "can't find “Export”" in model.prompts[2]
    assert s.carry_on("done") == "All done." and not s.on and rings.up is None
    assert not s.wants("next")


def test_leaving_it():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, model, rings, said = make(screen, STEP1)
    s.begin("show me")
    assert s.for_me("I've got it from here") and "yours" in s.over("I've got it from here")
    assert not s.on and rings.up is None and s.decline() is None
    screen.click = (1650, 25)
    time.sleep(0.1)
    assert len(model.prompts) == 1 and not said


def test_left_alone_for_long_he_leaves_it(monkeypatch):
    monkeypatch.setattr(show_how, "PATIENCE", 0.1)
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, _, rings, said = make(screen, STEP1)
    s.begin("show me")
    assert until(lambda: not s.on) and rings.up is None and not said


def test_a_password_manager_is_not_looked_at():
    screen = Screen(FILE)
    screen.program = "KeePassXC.exe"
    s, model, _, _ = make(screen)
    with pytest.raises(ActionError, match="password"):
        s.begin("show me")
    assert not model.prompts and not s.on


def test_trouble_later_on_is_said_once():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    s, _, rings, said = make(screen, STEP1, RuntimeError("no internet"))
    s.begin("show me")
    screen.click = (1650, 25)
    assert until(lambda: said) and "lost sight" in said[0] and not s.on and rings.up is None


# ---------- in Jarvis ----------
def jarvis(screen, *replies):
    cfg = load_config()
    cfg.raw = copy.deepcopy(cfg.raw)
    answers = []

    def ask(prompt, **kw):
        answers.append(prompt)
        return "Swing it round twice, sir."
    brain = Brain(cfg, ask=ask, actions=None, claude=None)
    model, rings = Model(*replies), Rings()
    brain.showing.ask, brain.showing.eyes, brain.showing._overlay, brain.showing.every = model, screen, rings, 0.02
    return brain, model, rings, answers


def test_through_the_brain():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    brain, model, rings, _ = jarvis(screen, STEP1, plan("done", "Done, sir."))
    said = "show me how to export this"
    assert brain.instant(said) is None
    d = brain.route(said)
    assert d.route == "show_how" and not brain.can_stream(d)
    r = brain.answer(said, d)
    assert r.spoken == "Click File, at the top left." and brain.history[-1] == (said, r.spoken) and rings.up
    assert brain.for_heads_up("next") and brain.instant("next") is None
    assert brain.answer("next", brain.local_route("next")).spoken == "Done, sir."
    assert brain.local_route("next") is None or brain.local_route("next").route != "show_how"


def test_stop_takes_the_circle_away():
    screen = Screen(FILE)
    screen.names = {"File": there(FILE)}
    brain, _, rings, _ = jarvis(screen, STEP1)
    brain.answer("show me how to export this")
    assert "yours" in brain.cancel_pending() and rings.up is None and brain.cancel_pending() is None


def test_something_that_is_not_on_a_computer_is_answered_in_words():
    brain, _, rings, answers = jarvis(Screen(FILE), plan("elsewhere"))
    r = brain.answer("show me how to cut a mango", brain._pointing("show me how to cut a mango"))
    assert r.spoken.startswith("Swing it") and len(answers) == 1 and not rings.seen and not brain.showing.on


def test_from_the_phone_he_only_tells():
    brain, model, rings, answers = jarvis(Screen(FILE))
    brain.away_speaker = types.SimpleNamespace()
    brain.answer("show me how to turn on dark mode")
    assert not model.prompts and not rings.seen and "aren't in front of it" in answers[0]


def test_switched_off():
    cfg = load_config()
    cfg.raw = copy.deepcopy(cfg.raw)
    cfg.raw["show_how"] = {"enabled": False}
    brain = Brain(cfg, ask=lambda *a, **k: "", actions=None, claude=None)
    assert brain.showing is None and "show_how" not in brain.cfg.routes and brain._pointing("show me how to turn on dark mode") is None


# ---------- the circle itself ----------
def test_pointing_and_hands_off_are_separate_messages(tmp_path):
    out = tmp_path / "told"
    o = Overlay([sys.executable, "-c", f"import sys; open({str(out)!r}, 'w').write(sys.stdin.read())"])
    o.point((10.4, 20, 30, 40), "Click File")
    o.hide()
    o.unpoint()
    o._proc.stdin.close()
    o._proc.wait(10)
    assert [json.loads(x) for x in out.read_text().splitlines()] == [{"circle": [10, 20, 30, 40], "text": "Click File"}, {"hide": True}, {"uncircle": True}]


@pytest.mark.parametrize("w,h", [(20, 20), (300, 30), (30, 300)])
def test_the_ring_goes_all_the_way_round_and_not_over_it(w, h):
    points = outline(w, h, 16)
    assert min(x for x, _ in points) < 16 and max(x for x, _ in points) > 16 + w and min(y for _, y in points) < 16 and max(y for _, y in points) > 16 + h
    assert all(0 <= x <= w + 32 and 0 <= y <= h + 32 for x, y in points)


def test_the_words_stay_on_the_screen():
    screen = (0, 0, 1920, 1080)
    for box in ((0, 0, 40, 40), (1880, 1040, 1920, 1080), (900, 500, 1000, 540)):
        x, y = beside(box, (400, 60), screen, 14)
        assert 0 <= x <= 1520 and 0 <= y <= 1020 and (y >= box[3] or y + 60 <= box[1])


def test_names_are_compared_without_their_shortcuts():
    assert _name("Bold (Ctrl+B)") == _name("Bold button") == "bold" and _name("Export") != _name("Export as PDF...")
