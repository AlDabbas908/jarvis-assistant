"""What makes a job with the mouse and keyboard end well: looking again before a press, notes, and no needless questions."""
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from test_screen import FakePC, FakeScreen, act

from jarvis.actions.screen import ScreenUser, Step, sounds_risky, step_prompt
from jarvis.claude_backend import ClaudeError
from jarvis.actions import screen as screen_mod

import json
import time


def reply(status="working", say="", *actions, note=""):
    return json.dumps({"status": status, "say": say, "note": note, "actions": list(actions)})


class Drawn(FakeScreen):
    """A screen with something on it. `shows` draws on it, and may be changed at any time."""

    def __init__(self):
        super().__init__()
        self.shows = [lambda d: d.rectangle((700, 400, 900, 440), fill="blue")]

    def capture(self, path, max_width):
        img = Image.new("RGB", (1600, 900), "white")
        for one in self.shows:
            one(ImageDraw.Draw(img))
        img.save(path)
        return img.size, img.size

    def hover(self, x, y): self.calls.append(("hover", x, y))
    def click(self, x, y, button="left", times=1, held=()): self.calls.append(("click", x, y, *held))

    @property
    def clicks(self): return [c for c in self.calls if c[0] == "click"]


def user(answer, **kw):
    """answer(n, screen) is what the model says to the nth look. It may change the screen while it thinks."""
    screen, prompts = Drawn(), []

    def ask(prompt, images, output_schema):
        prompts.append(prompt)
        return answer(len(prompts) - 1, screen)
    return ScreenUser(FakePC(), ask, screen, settle_seconds=0, **kw), screen, prompts


advert = lambda d: d.rectangle((500, 250, 1100, 600), fill="purple")  # noqa: E731
DOWNLOAD = act("click", 800, 420, label="press Download")


def test_an_advert_that_comes_up_while_he_thinks_is_not_pressed():
    def answer(n, screen):
        if n == 0:
            screen.shows.append(advert)
            return reply("working", "", DOWNLOAD)
        if n == 1:
            assert not screen.clicks
            screen.shows.pop()  # say that he closes it
            return reply("working", "", act("hover", 10, 10))
        return reply("working", "", DOWNLOAD) if n == 2 else reply("done", "Got it.")
    s, screen, prompts = user(answer)
    assert s.run("download it").text == "Got it."
    assert screen.clicks == [("click", 800, 420)]
    assert "not done, as something else had come up there" in prompts[1]


def test_a_page_that_always_moves_does_not_hold_him_up_for_ever():
    def answer(n, screen):
        screen.shows[1:] = [lambda d: d.rectangle((600, 300, 1000, 560), fill=(n * 90 % 256, 200, 0))]
        return reply("done", "Done.") if screen.clicks else reply("working", "", DOWNLOAD)
    s, screen, prompts = user(answer)
    assert s.run("press it").text == "Done." and len(prompts) == screen_mod.GLANCES + 2


def test_what_his_own_steps_change_nearby_does_not_stop_him():
    def answer(n, screen):
        return reply("working", "", act("click", 300, 300, label="click the name box"), act("type", text="Adam"), act("click", 300, 360, label="click the next box")) if n == 0 else reply("done", "Done.")
    s, screen, _ = user(answer)
    s.pc.type_text = lambda text: screen.shows.append(lambda d: d.rectangle((250, 290, 330, 310), fill="black"))
    s.run("fill it in")
    assert len(screen.clicks) == 2


def test_a_list_that_drops_down_over_the_next_click_does():
    def answer(n, screen):
        return reply("working", "", act("click", 300, 300, label="open the list"), act("click", 300, 360, label="tick the box")) if n == 0 else reply("done", "Done.")
    s, screen, prompts = user(answer)
    click = screen.click
    screen.click = lambda *a, **k: (click(*a, **k), screen.shows.append(lambda d: d.rectangle((200, 315, 500, 700), fill="grey")))
    s.run("tick it")
    assert len(screen.clicks) == 1 and "tick the box): not done" in prompts[1]


def test_he_does_not_type_into_a_program_that_has_come_to_the_front():
    def answer(n, screen):
        if n == 0:
            screen.program = "discord.exe"
            return reply("working", "", act("type", text="my essay"))
        return reply("done", "Done.")
    s, _, prompts = user(answer)
    s.run("type it")
    assert s.pc.calls == [] and "another program had come to the front" in prompts[1]


def test_notes_are_there_at_the_next_look_and_after_a_yes():
    answers = [reply("working", "", act("click", 800, 420, label="open the next one"), note="INV-7: 12.50"), reply("working", "", act("click", 800, 420, label="send it"))]
    s, _, prompts = user(lambda n, screen: answers[min(n, 1)])
    r = s.run("copy them")
    assert r.kind == "ask" and "INV-7: 12.50" in prompts[1] and any("INV-7: 12.50" in h for h in r.history)


def test_done_together_with_steps_means_the_steps_first():
    answers = [reply("done", "Saved.", act("click", 800, 420, label="press Save")), reply("done", "It is saved.")]
    s, screen, prompts = user(lambda n, screen: answers[n])
    assert s.run("save it").text == "It is saved." and len(screen.clicks) == 1 and len(prompts) == 2


def test_he_is_told_when_a_press_did_nothing():
    s, _, prompts = user(lambda n, screen: reply("done", "Done.") if n else reply("working", "", DOWNLOAD))
    s.run("press it")
    assert "nothing on the screen had changed" in prompts[1]


@pytest.mark.parametrize("bad", ["Sorry, what?", ClaudeError("it broke off")])
def test_one_lost_answer_does_not_end_the_job(bad):
    def answer(n, screen):
        if n == 0:
            if isinstance(bad, Exception):
                raise bad
            return bad
        return reply("done", "Done.")
    s, _, prompts = user(answer)
    assert s.run("do it").text == "Done." and len(prompts) == 2


def test_several_do_and_a_used_up_plan_does_at_once():
    s, _, prompts = user(lambda n, screen: "Sorry, what?")
    with pytest.raises(screen_mod.ActionError):
        s.run("do it")
    assert len(prompts) == screen_mod.MUDDLED

    def out(n, screen):
        raise ClaudeError("used up", "limit")
    s, _, prompts = user(out)
    with pytest.raises(ClaudeError):
        s.run("do it")
    assert len(prompts) == 1


def test_a_window_on_another_monitor_is_pressed_where_it_is():
    s, screen, prompts = user(lambda n, screen: reply("done", "Done.") if n else reply("working", "", DOWNLOAD))
    screen.origin, screen.monitors, seen = (-1600, 0), 2, []
    s.watch = lambda what, **d: seen.append((what, d.get("aside")))
    s.run("press it")
    assert screen.clicks == [("click", -800, 420)] and "There are 2 monitors" in prompts[0]
    assert ("look", True) in seen  # so that the marks aren't drawn on the main one


def test_a_key_held_and_a_menu_pointed_at():
    s, screen, _ = user(lambda n, screen: reply("done", "Done.") if n else reply("working", "", act("click", 800, 420, "ctrl"), act("hover", 5, 5), act("click", 800, 420, "Download")))
    s.run("press it")
    assert screen.calls[1:] == [("click", 800, 420, "ctrl"), ("hover", 6, 6), ("click", 800, 420)]


@pytest.mark.parametrize("label", ["open the Format menu", "confirm the meal choice", "confirm the Halal meal choice", "choose Block spacing", "open the post about chess", "change the sort order", "reset the zoom",
                                   "look at the order history", "remove the word Tuesday", "accept the suggestion"])
def test_what_only_sounds_risky(label):
    assert not sounds_risky(label) and not Step("click", label=label).needs_yes


@pytest.mark.parametrize("label", ["press Send", "place the order", "confirm the order", "open the post and delete it", "format the USB stick", "press Post", "block Omar", "reset the PC",
                                   "accept the terms", "confirm", "pay now", "Start my subscription", "start your free trial", "delete the block of text", "remove the account", "confirm the purchase",
                                   "accept the date and send", "confirm the order date", "accept and pay the entry", "open the order and pay",
                                   "confirm deletion of the selected entry", "accept the meeting time", "confirm the booking date", "confirm the appointment time", "accept the friend suggestion", "confirm sending my choice",
                                   "go to the order and place it", "open the post button", "press Put in order", "press Order by invoice", "press Book now", "delete the Word document", "remove the word list file and delete it", "press Continue, which submits the form"])
def test_what_is(label):
    assert sounds_risky(label)


def test_enter_in_a_spreadsheet_needs_no_yes_and_elsewhere_it_does():
    enter = act("keys", 0, 0, "enter", label="press Enter to confirm the Clamps total")

    def said(window, step):
        s, screen, _ = user(lambda n, screen: reply("done", "Done.") if n else reply("working", "", step))
        screen.front_window, screen.program = lambda: window, "EXCEL.EXE" if window.endswith("Excel") else "chrome.exe"
        return s.run("fill in the totals").kind
    assert said("Costs.xlsx - Excel", enter) == said("Costs - Google Sheets - Chrome", act("type", 0, 0, "=B2*C2\n", label="confirm the total")) == "done"
    assert said("Your basket - Chrome", enter) == said("Costs.xlsx - Excel", {**enter, "risky": True}) == said("Costs.xlsx - Excel", {**enter, "label": "send it"}) == "ask"
    assert said("Costs.xlsx - Excel", act("click", 800, 420, label="confirm the total")) == "ask"


def test_a_window_on_another_monitor_that_comes_up_between_his_steps_gets_no_click():
    s, screen, prompts = user(lambda n, screen: reply("done", "Done.") if n else reply("working", "", act("keys", 0, 0, "alt+tab"), DOWNLOAD))
    screen.origin, plain = (0, 0), screen.capture

    def capture(path, width):
        screen.origin = (-1600, 0) if s.pc.pressed else (0, 0)
        return plain(path, width)
    screen.capture = capture
    s.pc.pressed, press = [], s.pc.press
    s.pc.press = lambda combo: (s.pc.pressed.append(combo), press(combo))
    s.run("press it")
    assert not screen.clicks and "another monitor had come to the front" in prompts[1]


def test_the_users_mouse_is_noticed_while_a_program_opens(monkeypatch):
    s, screen, _ = user(lambda n, screen: reply("working", "", act("open", 0, 0, "notepad"), act("type", 0, 0, "x")), wait_seconds=0)
    s.settle = 0.01
    monkeypatch.setattr(screen_mod, "OPENS", 0.4)
    opened, plain = [], s.pc.open
    s.pc.open = lambda what: (opened.append(time.monotonic()), plain(what))
    screen.pointer = lambda: (500, 500) if opened and time.monotonic() - opened[0] > 0.2 else (0, 0)  # the user takes the mouse while it opens
    s.run("write x")
    assert ("open", "notepad") in s.pc.calls
    assert not any(c[0] == "type" for c in s.pc.calls)


@pytest.mark.parametrize("name", ["Confirm selection", "Confirm date and time", "Confirm deletion of entry", "Accept suggestion"])
def test_a_button_called_confirm_always_asks(name):
    s, screen, _ = user(lambda n, screen: reply("working", "", act("click", 800, 420, label="go on")))
    s.called_at = lambda x, y: (name, "button")
    assert s.run("pick it").kind == "ask" and not screen.clicks


def test_the_real_name_of_a_button_still_counts():
    s, screen, _ = user(lambda n, screen: reply("working", "", act("click", 800, 420, label="close the notice")))
    s.called_at = lambda x, y: ("Start my subscription", "button")
    assert s.run("download it").kind == "ask" and not screen.clicks


def test_what_he_is_told():
    p = step_prompt("x", 10, 10, [])
    assert "saving what the job asks you to save" in p and "hover" in p and "advert" in p and "monitors" not in p
