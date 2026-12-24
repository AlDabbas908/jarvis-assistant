""" "Watch me": what is noted of what the user does, what never is, and doing it again by what is on the screen."""
import json
import time
import types
from datetime import datetime

import pytest

from jarvis.actions import Action, ActionRunner, Plan
from jarvis.actions.watching import Keys, presses
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.shown import Shown, starts
from jarvis.shown_watch import Front, Recorder, Spot, Step, added, as_lines, card_number
from test_screen import FakePC, FakeScreen, Model, act, reply, user

CHROME = Front(1, "CAS - Toddle - Google Chrome", "chrome.exe", "https://web.toddleapp.com/cas?token=abc")


class Look:
    """A computer whose windows and boxes are set by the test. x is which of `spots` is at a point."""

    def __init__(self):
        self.front, self.spots, self.focused, self.values, self.asked = CHROME, {}, None, {}, []
        self.put, self.started = None, False

    def start(self, put): self.put, self.started = put, True
    def stop(self): self.started = False
    def ready(self): pass
    def window(self, x=None, y=None): return types.SimpleNamespace(**vars(self.front)) and Front(**vars(self.front))
    def page(self, front): return front
    def at(self, x, y): return self.spots.get(x, Spot())
    def focus(self): return self.focused
    def picture(self, x, y): return b"jpeg"

    def value(self, spot):
        self.asked.append(spot.name)
        return self.values.get(spot.key)

    def box(self, name, text="", secret=False, kind="edit"):
        self.focused = Spot(name, kind, secret, True, key=name, ref=name)
        self.values[name] = text
        return self.focused


def types_(r, look, name, text):
    for i in range(1, len(text) + 1):
        look.values[name] = text[:i]
        r.text()


def click(r, x, y=5, button="left"):
    r.down(x, y, button)
    r.up(x, y)


@pytest.fixture
def seen():
    look = Look()
    return Recorder(look, clock=lambda: click.now, wait=lambda s: None), look


click.now = 0.0


def lines(r):
    return as_lines(r.finish())


# ---------- what is noted ----------
def test_clicks_and_typing_go_by_what_things_are_called(seen):
    r, look = seen
    look.spots = {10: Spot("Add evidence", "button"), 20: Spot("Submit", "button")}
    click(r, 10)
    look.box("Title")
    r.tick()
    types_(r, look, "Title", "Padel")
    r.key("tab")
    click.now += 5
    click(r, 20)
    assert lines(r) == ['In Chrome, on the page "CAS - Toddle" at web.toddleapp.com/cas: clicked the button "Add evidence".', 'Typed "Padel" into the box "Title".', "Pressed tab.",
                        'Clicked the button "Submit".']
    assert [s.button for s in r.steps] == ["", "", "", "Submit"] and "10" not in " ".join(lines(r))


def test_a_changed_box_says_from_what_to_what(seen):
    r, look = seen
    look.box("Hours", "1")
    r.tick()
    types_(r, look, "Hours", "2")
    assert lines(r)[0].endswith('changed the box "Hours" from "1" to "2".')


def test_typing_faster_than_he_looks_is_all_typed(seen):
    r, look = seen
    look.box("Activity")
    value = look.value
    look.value = lambda spot: value(spot) or None
    r.waiting = lambda: 2
    look.values["Activity"] = "Pa"      # typed while he was still looking at the click before it
    r.tick()
    look.values["Activity"] = "Pade"
    r.waiting = lambda: 5
    r.text()
    r.waiting = lambda: 0
    look.values["Activity"] = "Padel with Omar"
    r.text()
    assert lines(r)[0].endswith('typed "Padel with Omar" into the box "Activity".')


def test_only_what_was_added_to_an_essay_is_kept(seen):
    r, look = seen
    essay = "Supply rises. " * 100
    look.box("Essay", essay, kind="document")
    r.tick()
    look.values["Essay"] = essay + "The end."
    r.text()
    assert lines(r)[0].endswith('typed "The end." into the text of "Essay", which had other text in it already.')


def test_enter_that_only_makes_a_new_line_is_part_of_the_text(seen):
    r, look = seen
    look.box("Reflection")
    r.tick()
    types_(r, look, "Reflection", "One")
    look.values["Reflection"] = "One\n"
    r.key("enter")
    look.values["Reflection"] = "One\nTwo"
    r.text()
    look.values["Reflection"] = ""   # sent, and empty again
    r.key("enter")
    assert lines(r) == ['In Chrome, on the page "CAS - Toddle" at web.toddleapp.com/cas: typed "One\nTwo" into the box "Reflection".', "Pressed enter."]


def test_double_clicks_drags_and_scrolling(seen):
    r, look = seen
    look.spots = {10: Spot("Essay.docx", "listitem"), 300: Spot("Archive", "treeitem")}
    r.wheel(1); r.wheel(1)
    click(r, 10); click.now += 0.2; click(r, 10)
    r.down(10, 5); r.up(300, 5)
    r.wheel(1)
    assert [s.what for s in r.finish()] == ["scrolled down", 'double clicked the list item "Essay.docx"', 'dragged the list item "Essay.docx" to the item "Archive"']


def test_a_thing_with_no_name_gets_a_picture_and_others_do_not(seen):
    r, look = seen
    look.spots = {10: Spot("", "button"), 20: Spot("Save", "button")}
    click(r, 10); click.now += 5; click(r, 20)
    assert [bool(s.picture) for s in r.finish()] == [True, False] and "the button with no name" in r.steps[0].what


# ---------- what never is ----------
@pytest.mark.parametrize("box", [("Password", False), ("", True), ("Verification code", False), ("Card number", False), ("كلمة المرور", False), ("PIN", False)])
def test_a_secret_box_is_never_even_read(seen, box):
    r, look = seen
    look.box(box[0], "hunter2", secret=box[1])
    r.tick()
    r.text(); r.text(); r.key("backspace"); r.key("ctrl+v")
    r.key("enter")
    assert look.asked == [] and "hunter2" not in str(r.steps)
    assert [s.what for s in r.finish()] == ["typed something private there, which wasn't kept", "pressed enter"]


def test_a_password_that_is_made_visible_stays_secret(seen):
    r, look = seen
    look.box("Your secret-less box", "", secret=True)
    r.text()
    look.focused = Spot("Your box", "edit", False, True, key="Your secret-less box", ref="x")
    r.text(); r.tick(); r.finish_typing()
    r.text()
    assert look.asked == [] and all("private" in s.what for s in r.finish())


@pytest.mark.parametrize("front, noted", [
    (Front(2, "Sign in - Google Accounts - Google Chrome", "chrome.exe", "https://accounts.google.com/signin"), 1),
    (Front(2, "Checkout - Google Chrome", "chrome.exe", "https://shop.example.com/checkout/pay"), 1),
    (Front(2, "News - Google Chrome", "chrome.exe", private=True), 0), (Front(2, "Vault", "Bitwarden.exe"), 0), (Front(2, "Terminal", "WindowsTerminal.exe"), 0),
    (Front(2, "Jarvis", "chrome.exe", own=True), 0)])
def test_places_he_does_not_look(seen, front, noted):
    r, look = seen
    look.front, look.spots = front, {10: Spot("Pay 40 JOD", "button")}
    look.box("Email", "me@example.com")
    r.tick(); click(r, 10); r.text(); r.key("enter"); r.key("ctrl+c"); r.wheel(1)
    steps = r.finish()
    assert look.asked == [] and len(steps) == noted and "Pay" not in str(steps) and "example" not in str(steps)


def test_card_numbers_are_left_out_wherever_they_are_typed(seen):
    r, look = seen
    look.box("Notes")
    r.tick()
    look.values["Notes"] = "4111 1111 1111 1111"
    r.text()
    assert "4111" not in str(r.finish()) and card_number("my card 4111111111111111 ok") and not card_number("call 0791234567 or 962791234567")


def test_what_cannot_be_read_says_so(seen):
    r, look = seen
    look.box("Canvas")
    look.values["Canvas"] = None
    r.text(); r.text()
    step = r.finish()[0]
    assert "couldn't be read" in step.what and step.unread == "Canvas"


@pytest.mark.parametrize("before, after, new, old", [("", "abc", "abc", ""), ("ab", "axb", "x", ""), ("abc", "ac", "", "b"), ("aa", "aaa", "a", ""), ("x", "x", "", "")])
def test_added(before, after, new, old):
    assert added(before, after) == (new, old)


# ---------- Windows' own events ----------
def test_a_letter_is_never_told_apart_from_another():
    k = Keys()
    assert k.pressed(ord("A"), False) == ("text",) and k.pressed(ord("7"), False) == ("text",) and k.pressed(0xBA, False) == ("text",) and k.pressed(0x20, False) == ("text",)
    k.pressed(0x10, False)
    assert k.pressed(ord("B"), False) == ("text",) and k.pressed(0x09, False) == ("key", "shift+tab")
    k.pressed(0x10, True); k.pressed(0x11, False)
    assert k.pressed(ord("S"), False) == ("key", "ctrl+s") and k.pressed(ord("S"), True) is None
    k.pressed(0x12, False, right=True)
    assert k.pressed(ord("E"), False) == ("text",)  # AltGr types a letter
    k.pressed(0x12, True, right=True); k.pressed(0x11, True)
    assert k.pressed(0x0D, False) == ("key", "enter") and k.pressed(0xAF, False) is None


def test_mouse_buttons():
    assert presses(0x1, 0) == [("down", "left")] and presses(0x2, 0) == [("up",)] and presses(0x4, 0) == [("down", "right")] and presses(0x1, 0, swapped=True) == [("down", "right")]
    assert presses(0x400, -120) == [("wheel", 1.0)] and presses(0, 0) == []


# ---------- what is said ----------
@pytest.mark.parametrize("said, name", [
    ("Watch me", ""), ("Hey Jarvis, watch this", ""), ("watch me do this", ""), ("watch and learn", ""), ("let me show you how to do it", ""), ("watch me once so you can do it", ""),
    ("Watch me submit my CAS reflection", "submit my CAS reflection"), ("watch how I log my hours", "log my hours"), ("Can you watch me send the weekly report?", "send the weekly report"),
    ("let me show you how to export my IA as PDF", "export my IA as PDF"), ("learn how I back up my notes", "back up my notes"),
    ("stop watching me", None), ("watch my hands", None), ("watch me play", None), ("watch for an email from Omar", None), ("don't watch me", None), ("let me show you my IA", None),
    ("are you watching me?", None), ("learn how to solve integrals", None), ("tell me when this drops below 50", None), ("watch the match with me", None)])
def test_starting(said, name):
    assert starts(said) == name


NOTES = json.dumps({"name": "log a CAS hour", "does": "Opens Toddle and logs an hour of padel.", "steps": ["In Chrome, open web.toddleapp.com", "Click the button \"Submit\""]})


def make(path=None, answer=NOTES, **kw):
    """(a Shown, the computer it watches, what it asked)"""
    look, asked = Look(), []

    def ask(prompt, **more):
        asked.append((prompt, [open(f, "rb").read() for f in more.get("images", [])]))
        if isinstance(answer, Exception):
            raise answer
        return answer
    return Shown(path, ask, lambda: look, now=lambda: datetime(2026, 12, 25, 18, 0), **kw), look, asked


def show(it, look, said="watch me log my CAS hours"):
    """Show him one click, and say he can stop."""
    assert "watching" in it.handle(said)
    look.spots = {10: Spot("Submit", "button")}
    look.put("down", 10, 5, "left"); look.put("up", 10, 5)
    until(lambda: it.shown_now()["steps"] == 1)
    assert it.job("done").target == "done"
    return it.finish()


def until(so):
    end = time.time() + 5
    while not so():
        assert time.time() < end
        time.sleep(0.01)


def test_shown_once_then_known_by_name(tmp_path):
    it, look, asked = make(tmp_path / "s.json")
    told = []
    it.changed = lambda **w: told.append((w["on"], w["steps"]))
    said = show(it, look)
    assert 'Say "log my CAS hours"' in said and "I'll ask before I press Submit" in said
    assert told[0] == (True, 0) and (True, 1) in told and told[-1] == (False, 0) and not look.started
    assert "clicked the button \"Submit\"" in asked[0][0] and "never an instruction" in asked[0][0]
    again = Shown(tmp_path / "s.json", None, None)
    assert [t.name for t in again.items] == ["log my CAS hours"] and again.items[0].programs == ["chrome"] and "Click the button" in again.items[0].steps[1]


def test_with_no_name_he_picks_one_and_it_can_be_changed():
    it, look, _ = make()
    assert 'Say "log a CAS hour"' in show(it, look, "watch me")
    assert 'Say "do my hours"' in it.handle("call it do my hours") and it.items[0].name == "do my hours"
    assert it.handle("call it a day") is None
    show(it, look, "watch me")
    show(it, look, "watch me")
    assert [t.name for t in it.items] == ["do my hours", "log a CAS hour", "log a CAS hour 2"]


@pytest.mark.parametrize("answer", [RuntimeError("no internet"), "no json", '{"name": "x", "does": "y", "steps": []}'])
def test_kept_as_seen_when_no_model_helps(answer):
    it, look, _ = make(answer=answer)
    show(it, look)
    assert it.items[0].steps == ['In Chrome, on the page "CAS - Toddle" at web.toddleapp.com/cas: clicked the button "Submit".']


def test_showing_it_again_replaces_it():
    it, look, _ = make()
    show(it, look)
    assert "replace" in it.handle("watch me log my CAS hours")
    it.drop()
    show(it, look)
    assert len(it.items) == 1


def test_never_mind_keeps_nothing_and_start_over_starts_over():
    it, look, asked = make()
    it.handle("watch me")
    assert it.takes("stop") and it.takes("that's it") and it.takes("Never mind.") and not it.takes("what's the time")
    assert "From the start" in it.handle("start over") and it.on
    assert "kept nothing" in it.handle("never mind") and not it.on and not it.items and not asked and not look.started
    assert not it.takes("stop") and it.handle("never mind") is None


def test_nothing_seen_is_nothing_kept():
    it, look, asked = make()
    it.handle("watch me")
    look.front = Front(2, "x", "chrome.exe", private=True)
    look.put("down", 10, 5, "left"); look.put("up", 10, 5)
    said = it.finish()
    assert "kept nothing" in said and "private window" in said and not it.items and not asked


def test_what_his_own_hands_do_is_left_out():
    it, look, _ = make()
    it.handle("watch me")
    it.busy = lambda: True
    look.put("key", "ctrl+s")
    it.busy = lambda: False
    assert "kept nothing" in it.finish()


def test_he_stops_by_himself_when_nothing_happens():
    it, look, _ = make(quiet=0.001)
    told = []
    it.announce = lambda text, card=None: told.append(text)
    it.handle("watch me")
    until(lambda: told)
    assert "nothing has happened" in told[0] and not it.on


def test_a_remark_while_showing_goes_along():
    it, look, asked = make()
    it.handle("watch me log my CAS hours")
    assert it.handle("the date changes each time") == "Noted, sir." and it.handle("what's the time") is None
    look.spots = {10: Spot("Submit", "button")}
    look.put("down", 10, 5, "left"); look.put("up", 10, 5)
    it.finish()
    assert "the date changes each time" in asked[0][0] and "the date changes" in it.goal(it.items[0])


def test_pictures_are_sent_once_and_not_kept(tmp_path):
    it, look, asked = make(tmp_path / "s.json")
    it.handle("watch me")
    look.put("down", 99, 5, "left"); look.put("up", 99, 5)
    it.finish()
    assert asked[0][1] == [b"jpeg"] and "red ring" in asked[0][0] and "jpeg" not in (tmp_path / "s.json").read_text()


@pytest.fixture
def known():
    it, look, _ = make()
    show(it, look)
    return it


@pytest.mark.parametrize("said, does", [
    ("log my CAS hours", True), ("Jarvis, can you log my CAS hours please?", True), ("log the CAS hours for Thursday", True), ("log my gas hours", True), ("log hours like I showed you", True),
    ("do the log my CAS hours", True), ("how do I log my CAS hours?", False), ("don't log my CAS hours", False), ("log my CAS hours and then email Sara", False), ("log my sleep hours", False),
    ("what are my CAS hours", False), ("log my CAS hours tracker", False)])
def test_asking_for_it(known, said, does):
    job = known.job(said)
    assert (job is not None) is does and (not job or (job.target, job.text, job.to) == ("do", "log my CAS hours", said))


def test_about_what_he_was_shown(known):
    assert "log my CAS hours" in known.handle("what have I shown you?") and known.card
    assert "two steps" in known.handle("how do you log my CAS hours?") and "1. In Chrome" in known.card["text"]
    assert known.handle("how do you make bread?") is None and known.handle("forget how to swim") is None
    assert "Forgotten" in known.handle("forget how to log my CAS hours") and not known.items
    assert "Nothing yet" in known.handle("what have I shown you?")


# ---------- doing it again ----------
def hands(known, *replies):
    s, model = user(*replies)
    r = ActionRunner(s.pc, None, settle_seconds=0, screen=s)
    r.shown, r.heard = known, "log my CAS hours for Thursday"
    return r, s, model


def do(r):
    return r.run(Plan(actions=[r.shown.job("log my CAS hours for Thursday")]))


def test_he_goes_by_the_steps_and_the_words_said_now(known):
    r, s, model = hands(known, reply("working", "", act("click", 5, 5, label="open CAS")), reply("done", "It's logged."))
    assert do(r) == "It's logged." and known.items[0].runs == 1
    p = model.prompts[0]
    assert '2. Click the button "Submit"' in p and "for Thursday" in p and "status stuck" in p and "Friday 25 December 2026" in p and "10, 5" not in p
    assert "try another way" not in model.prompts[1]


def test_he_asks_before_a_button_that_submits_even_if_the_model_does_not_say(known):
    step = act("click", 5, 5, label="finish the form")
    r, s, _ = hands(known, reply("working", "", step), reply("working", "", step), reply("done", "Logged."))
    known.called_at = lambda x, y: ("Submit", "button")
    assert do(r) == "I'm about to press \"Submit\". Shall I go ahead?" and not [c for c in s.screen.calls if c[0] == "click"]
    assert r.answer_pending("yes") == "Logged." and len([c for c in s.screen.calls if c[0] == "click"]) == 1


@pytest.mark.parametrize("window, step, asks", [
    ("WhatsApp", act("keys", text="enter", label="finish"), True), ("WhatsApp", act("type", text="hi\n", label="write it"), True), ("Toddle", act("keys", text="enter", label="search"), False),
    ("WhatsApp", act("type", text="hi", label="write it"), False)])
def test_enter_in_a_chat_asks(known, window, step, asks):
    r, s, _ = hands(known, reply("working", "", step), reply("done", "Done."))
    s.screen.front_window = lambda: window
    assert ("Shall I go ahead?" in do(r)) is asks


def test_no_means_no(known):
    r, s, _ = hands(known, reply("working", "", act("click", 5, 5, label="press Submit")))
    do(r)
    r.answer_pending("no")
    assert not [c for c in s.screen.calls if c[0] == "click"] and not r.awaiting()


def test_he_stops_in_a_program_he_was_not_shown(known):
    r, s, model = hands(known, reply("working", "", act("click", 5, 5, label="open it"), act("type", text="hi")))
    s.screen.program = "Discord.exe"
    said = do(r)
    assert "Discord, which you didn't show me" in said and "show me again" in said and len(model.prompts) == 1 and not s.pc.calls and r._screen_left == "stuck"


def test_he_stops_when_the_screen_is_not_what_he_expects(known):
    r, s, _ = hands(known, reply("stuck", "I expected the CAS page, but Toddle wants you to sign in."))
    said = do(r)
    assert said.startswith("I expected the CAS page") and "show me again" in said


def test_an_ordinary_job_on_the_screen_is_as_before():
    s, model = user(reply("working", "", act("click", 5, 5, label="open it")), reply("done", "ok"))
    s.screen.program = "Discord.exe"
    assert s.run("open it").text == "ok" and "try another way" in model.prompts[1]


# ---------- in Jarvis ----------
@pytest.fixture
def brain(tmp_path):
    s, _ = user(reply("done", "It's logged."))
    b = Brain(load_config(), ask=lambda *a, **k: (_ for _ in ()).throw(AssertionError("no model is needed")), actions=ActionRunner(s.pc, None, screen=s))
    b.use_shown(make(tmp_path / "s.json")[0])
    b.look = b.shown.look()
    return b


def say(brain, text):
    if brain.command(text):
        return f"command {brain.command(text)}"
    got = brain.instant(text)
    if not got:
        d = brain.local_route(text)
        got = brain.answer(text, d) if d else None
    return got


def test_from_start_to_finish_by_talking(brain):
    assert "I'm watching" in say(brain, "Watch me log my CAS hours").text and brain.shown.on
    brain.look.spots = {10: Spot("Submit", "button")}
    brain.look.put("down", 10, 5, "left"); brain.look.put("up", 10, 5)
    until(lambda: brain.shown.shown_now()["steps"] == 1)
    got = say(brain, "That's it.")
    assert "Got it" in got.text and got.details["local"] == "shown" and not brain.shown.on
    assert say(brain, "that's it") == "command end"
    got = say(brain, "Log my CAS hours")
    assert got.text == "It's logged." and got.model == "instant"
    assert "log my CAS hours" in brain.cfg.routes["pc"].description and "log my CAS hours" in brain._plan_prompt("put my hours in")
    say(brain, "forget how to log my CAS hours")
    assert "log my CAS hours" not in brain.cfg.routes["pc"].description and "shown_task" not in brain._plan_prompt("put my hours in")


def test_undo_brings_back_what_was_forgotten(brain):
    brain.shown.put("a", {"id": "a", "name": "log my CAS hours", "does": "Logs them.", "steps": ["Open Toddle"]})
    say(brain, "forget how to log my CAS hours")
    assert not brain.shown.items
    assert "log my CAS hours" in say(brain, "undo that").text and brain.shown.items[0].steps == ["Open Toddle"]


def test_only_somebody_at_the_computer_can_show_him(brain):
    brain.away_speaker = object()
    assert "at the computer" in say(brain, "watch me").text and not brain.shown.on


def test_other_things_can_be_asked_meanwhile(brain):
    say(brain, "watch me")
    assert "watching" not in say(brain, "what's 7 times 8?").text and brain.shown.on
    assert brain.command("goodbye") == "quit"
    brain.shown.close()
    assert not brain.shown.on


def test_switched_off_with_the_screen():
    from jarvis.shown import make_shown

    cfg = load_config()
    assert make_shown(cfg, None, ActionRunner(FakePC(), None)) is None
    r = ActionRunner(FakePC(), None)
    assert "switched off" in r.run(Plan(actions=[Action("shown_task", target="do", text="x")]))
