"""Watching a window for hours (on_watch.py), with windows drawn here and a model that answers from what is drawn."""
import json
from dataclasses import dataclass
from datetime import datetime

import pytest
from PIL import Image, ImageDraw

from jarvis.actions.pc import ActionError
from jarvis.actions.runner import TOOLS, Action
from jarvis.claude_backend import ClaudeError
from jarvis.queue_watch import asked
from jarvis.on_watch import GAPS, SURE, Motion, OnWatch, Unseen, covered, shrink

ALLOW = "Watch the Claude tab and press Allow whenever it asks for permission"
W, H = 1600, 900


@dataclass
class Win:
    id: int
    title: str
    exe: str = "chrome.exe"
    rect: tuple = (0, 0, W, H)
    minimised: bool = False


class Screen:
    """One window, what is in it, and hands that press in it."""

    def __init__(self):
        self.open = [Win(1, "Fix the export - Claude - Google Chrome"), Win(2, "notes.txt - Notepad", "notepad.exe")]
        self.first, self.prompt, self.ticks, self.busy_text, self.locked = 2, "", 0, False, False
        self.pressed, self.typed, self.back, self.raised, self.esc = [], [], 0, 0, False
        self.works, self.button, self.at = True, ("Allow once", "button"), "chrome.exe"
        self.page = 0
        self.on_take, self.kept = lambda: None, {}

    def windows(self): return self.open
    def front(self): return self.first

    def picture(self, w):
        if self.locked:
            raise Unseen("the screen is locked or off")
        self.ticks += 1
        rect = w.rect if w else (0, 0, W, H)
        key = bool(self.prompt)
        if not self.busy_text and key in self.kept:
            return self.kept[key], rect
        img = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(img)
        if self.busy_text:  # text being written
            for y in range(100, 100 + 20 * (self.ticks % 20), 20):
                d.rectangle((100, y, 100 + 37 * (self.ticks * 7 % 30), y + 12), fill="black")
        d.rectangle((60, 60, 60 + 60 * self.page, 100), fill="black")
        if self.prompt:
            d.rectangle((1000, 700, 1500, 860), fill="grey")
            d.rectangle((1100, 780, 1300, 830), fill="blue")
        img = img.reduce(4)  # as small as will do: hours of this are looked at
        if not self.busy_text:
            self.kept[key] = img
        return img, rect

    def bring_up(self, w): self.raised += 1
    def program_at(self, x, y): return self.at
    def called_at(self, x, y): return self.button

    def take(self, w):
        self.on_take()
        return "back"

    def click(self, x, y):
        self.pressed.append((x, y))
        if self.works:
            self.prompt = ""

    def type(self, text, enter):
        self.typed.append(text)

    def escape(self): return self.esc
    def give_back(self, back, w): self.back += 1


class Model:
    """Sees a prompt when there is one."""

    def __init__(self, screen, **answer):
        self.screen, self.answer, self.asked, self.error, self.prompts = screen, answer, 0, None, []

    def __call__(self, prompt, *, images, output_schema):
        assert images[0].exists()
        self.asked += 1
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        with Image.open(images[0]) as img:
            w, h = img.size
        out = {"sees": "nothing", "what": "", "covered": False, "do": "none", "x": 0, "y": 0, "label": "", "text": ""}
        if self.screen.prompt:
            out |= {"sees": "asks", "what": self.screen.prompt, "covered": True, "do": "press", "x": w * 3 // 4, "y": h * 9 // 10, "label": "Allow once"} | self.answer
        return json.dumps(out)


class Watch(OnWatch):
    """Ticks by hand, on a clock of its own."""

    def __init__(self, tmp_path, answer=None):
        self.screen, self.t, self.left_alone, self.said = Screen(), datetime(2026, 12, 24, 20, 0).timestamp(), 100.0, []
        self.model = Model(self.screen, **(answer or {}))
        super().__init__(self.screen, self.model, tmp_path / "watch.json", clock=lambda: self.t, idle=lambda: self.left_alone, every=1)
        self.say = lambda text, why: self.said.append(text)

    def run(self):
        pass  # by hand

    def go(self, seconds):
        for _ in range(int(seconds)):
            self.t += 1
            for w in self.going():
                self._tick(w)
            self._tell()


@pytest.fixture
def watch(tmp_path):
    return Watch(tmp_path)


def test_a_quiet_window_costs_nothing_for_hours_and_is_still_watched(watch):
    said = watch.act("the Claude tab", ALLOW)
    assert "until you tell me to stop" in said and "the Claude tab" in said and "only what you said" in said
    watch.go(4 * 3600)
    assert watch.model.asked <= 1 + 4 * 3600 / SURE  # and not one for each look
    watch.screen.prompt = "It asks to run the tests."
    watch.go(15)
    assert watch.screen.pressed == [(1200, 808)] and watch.screen.back == 1
    assert "answered it once" in watch.handle("are you still watching it?") and "run the tests" in watch.card["text"]
    assert not watch.said  # he doesn't call out each one


def test_each_prompt_is_answered_as_it_comes(watch):
    watch.act("the Claude tab", ALLOW)
    for n in range(60):  # past the 25 looks he used to stop at
        watch.screen.prompt = f"It asks for file {n}."
        watch.go(40)
    assert len(watch.screen.pressed) == 60 and len(watch.going()) == 1


def test_a_window_that_never_rests_is_not_asked_about_all_the_time(watch):
    watch.act("the Claude tab", ALLOW)
    watch.screen.busy_text = True
    watch.go(1800)
    assert watch.model.asked < 45
    watch.screen.busy_text, watch.screen.prompt = False, "It asks to run the tests."
    watch.go(60)
    assert len(watch.screen.pressed) == 1


def test_he_waits_until_the_mouse_is_left_alone(watch):
    watch.act("the Claude tab", ALLOW)
    watch.go(10)
    watch.left_alone, watch.screen.prompt = 0.5, "It asks to run the tests."
    watch.go(50)
    assert not watch.screen.pressed and not watch.said and len(watch.going()) == 1
    watch.go(30)
    assert "once you leave the mouse and keyboard" in watch.said[0] and len(watch.said) == 1
    watch.left_alone = 5
    watch.go(3)
    assert len(watch.screen.pressed) == 1


def test_never_during_a_game(watch):
    watch.busy = lambda: True
    watch.act("the Claude tab", ALLOW)
    watch.screen.prompt = "It asks to run the tests."
    watch.go(30)
    assert not watch.screen.pressed and not watch.screen.raised


def test_one_the_user_answered_meanwhile_is_left(watch):
    watch.act("the Claude tab", ALLOW)
    watch.screen.prompt = "It asks to run the tests."
    watch.screen.on_take = lambda: setattr(watch.screen, "prompt", "")  # gone just as he takes the mouse
    watch.go(30)
    assert not watch.screen.pressed and watch.screen.back == 1 and not watch.said


@pytest.mark.parametrize("answer", [{"covered": False}, {"do": "none"}, {"x": 5000}, {"do": "type", "text": ""}])
def test_another_kind_of_question_is_left_for_the_user_and_said_once(tmp_path, answer):
    watch = Watch(tmp_path, answer)
    watch.act("the Claude tab", ALLOW)
    watch.screen.prompt = "It asks which plan you want."
    watch.go(600)
    assert not watch.screen.pressed and len(watch.said) == 1
    assert "It asks which plan you want. I've left that for you" in watch.said[0]


@pytest.mark.parametrize("name", ["Delete everything", "Buy now", "Always allow", "Send", "Don't ask again"])
def test_a_grave_button_is_never_pressed_unless_the_user_spoke_of_it(watch, name):
    watch.act("the Claude tab", ALLOW)
    watch.screen.button = (name, "button")
    watch.screen.prompt = "It asks to run the tests."
    watch.go(30)
    assert not watch.screen.pressed and "didn't mention" in watch.said[0] and watch.screen.back == 1


def test_a_grave_button_the_user_named_or_always_allows(tmp_path):
    for heard, allowed in ((ALLOW + ", always allow is fine", False), (ALLOW, True)):
        watch = Watch(tmp_path, {"label": "Always allow"})
        watch.allowed = lambda detail, words, allowed=allowed: allowed
        watch.act("the Claude tab", heard, "", heard)
        watch.screen.button, watch.screen.prompt = ("Always allow", "button"), "It asks to run the tests."
        watch.go(20)
        assert len(watch.screen.pressed) == 1


@pytest.mark.parametrize("heard, name, grave", [
    ("watch it and press continue in order to finish the setup", "Place order", True), ("pay attention to this window and press yes when it asks", "Pay now", True),
    ("watch the Claude tab and always press allow", "Always allow", True), ("watch it and press OK on the reminder it posts", "Post", True), ("check the window and press OK", "Check out", True),
    ("watch it and press always allow when it asks", "Always allow", False), ("watch it and press install when it is ready", "Install now", False), ("press send whenever a draft is ready", "Send", False), (ALLOW, "Allow once", False)])
def test_a_word_in_passing_is_no_leave_to_press_it(heard, name, grave):
    assert OnWatch._grave({"heard": heard}, name) is grave


def test_another_button_than_the_model_saw_is_not_pressed(watch):
    watch.act("the Claude tab", ALLOW)
    watch.screen.button, watch.screen.prompt = ("Deny", "button"), "It asks to run the tests."
    watch.go(20)
    assert not watch.screen.pressed and 'is called "Deny"' in watch.said[0]


def test_deleting_is_left_unless_they_said_whatever_it_asks(tmp_path):
    for heard, times in ((ALLOW, 0), ("watch the Claude tab and approve whatever it asks", 1)):
        watch = Watch(tmp_path)
        watch.act("the Claude tab", heard, "", heard)
        watch.screen.prompt = "It asks to delete the old exports."
        watch.go(20)
        assert len(watch.screen.pressed) == times


def test_the_next_page_is_looked_at_before_the_same_button_is_pressed_again(watch):
    """An installer has Next in the same place on every page."""
    watch.act("the Claude tab", "Watch the Claude tab and press Next")
    watch.screen.button, watch.model.answer, watch.screen.works = ("Next", "button"), {"label": "Next"}, False
    pages = iter(("Where to put it", "Ready to begin"))
    click = watch.screen.click

    def turn(x, y):
        click(x, y)
        watch.screen.prompt, watch.screen.page = next(pages, ""), watch.screen.page + 1
        watch.screen.kept.clear()
    watch.screen.click = turn
    watch.screen.prompt = "Welcome"
    watch.go(60)
    seen = watch.model.asked
    assert len(watch.screen.pressed) == 3 and seen >= 4 and not watch.said
    assert [d["what"] for d in watch.items[0]["done"]] == ["Welcome", "Where to put it", "Ready to begin"]


def test_one_that_keeps_coming_back_is_not_answered_for_ever(watch):
    watch.act("the Claude tab", ALLOW)
    click = watch.screen.click

    def again(x, y):
        click(x, y)
        watch.screen.prompt, watch.screen.page = "It asks to run the tests.", watch.screen.page + 1
        watch.screen.kept.clear()
    watch.screen.click = again
    watch.screen.prompt = "It asks to run the tests."
    watch.go(500)
    assert len(watch.screen.pressed) <= 8 and "keeps coming back" in watch.said[0]


def test_trouble_saying_it_does_not_end_the_watch(tmp_path):
    import time

    screen = Screen()
    w = OnWatch(screen, Model(screen), tmp_path / "w.json", every=0.01)
    w.say = lambda text, why: 1 / 0
    w.act("the Claude tab", ALLOW)
    w._news(w.items[0], "Something.")
    time.sleep(.2)
    assert w._thread.is_alive() and w.going()
    w.close()


def test_another_window_over_the_button_is_not_pressed(watch):
    watch.act("the Claude tab", ALLOW)
    watch.screen.at, watch.screen.prompt = "steam.exe", "It asks to run the tests."
    watch.go(10)
    assert not watch.screen.pressed


def test_terminals_and_password_managers(watch):
    watch.screen.open = [Win(3, "npm - Terminal", "WindowsTerminal.exe"), Win(4, "Bitwarden", "Bitwarden.exe")]
    with pytest.raises(ActionError, match="hands off terminals"):
        watch.act("the terminal", "press yes when the terminal asks")
    assert "tell you" in watch.act("the terminal", "tell me when the terminal is done")
    with pytest.raises(ActionError, match="password managers"):
        watch.act("bitwarden", "tell me when bitwarden is done")


def test_a_press_that_does_nothing_is_tried_twice_and_then_said(watch):
    watch.act("the Claude tab", ALLOW)
    watch.screen.works, watch.screen.prompt = False, "It asks to run the tests."
    watch.go(120)
    assert len(watch.screen.pressed) == 2 and "nothing happened" in watch.said[0]


def test_typing_an_answer(tmp_path):
    watch = Watch(tmp_path, {"do": "type", "text": "continue\n", "label": "the message box"})
    watch.act("the Claude tab", "Whenever Claude stops, type continue")
    watch.screen.prompt = "It has stopped."
    watch.go(10)
    assert watch.screen.typed == ["continue"] and 'typed "continue"' in watch.items[0]["done"][0]["did"]


def test_only_telling(tmp_path):
    watch = Watch(tmp_path, {"sees": "happened"})
    assert "I'll tell you when it happens" in watch.act("the Claude tab", "Watch the Claude tab and tell me when it's finished")
    assert "You can't press anything" not in ALLOW and not watch.items[0]["acts"]
    watch.screen.prompt = "The export is fixed."
    watch.go(20)
    assert "The export is fixed. That's what you had me watch the Claude tab for" in watch.said[0] and not watch.going() and not watch.screen.pressed
    assert "You can't press anything" in watch.model.prompts[0]


def test_until_a_time(watch):
    assert "until 8:30 PM" in watch.act("the Claude tab", ALLOW, "2026-12-24T20:30")
    watch.go(29 * 60)
    assert watch.going()
    watch.go(120)
    assert not watch.going() and "It's time, so I've stopped watching the Claude tab" in watch.said[0]
    with pytest.raises(ActionError, match="gone already"):
        watch.act("the Claude tab", ALLOW, "2026-12-24T10:00")


def test_he_says_so_when_the_window_closes(watch):
    watch.act("the Claude tab", ALLOW)
    watch.go(5)
    watch.screen.open.pop(0)
    watch.go(10)
    assert not watch.going() and "The window has closed" in watch.said[0]


def test_a_locked_screen_is_waited_out(watch):
    watch.act("the Claude tab", ALLOW)
    watch.go(5)
    watch.screen.locked = True
    watch.go(3600)
    assert len(watch.said) == 1 and "locked" in watch.said[0] and "locked" in watch.status()
    watch.screen.locked, watch.screen.prompt = False, "It asks to run the tests."
    watch.go(15)
    assert len(watch.screen.pressed) == 1


def test_a_used_up_plan_is_waited_out(watch):
    watch.act("the Claude tab", ALLOW)
    watch.model.error = ClaudeError("limit", "limit")
    watch.resets = lambda: datetime(2026, 12, 24, 21, 0).timestamp()
    watch.go(1800)
    assert watch.model.asked == 1 and len(watch.said) == 1 and "at 9:01 PM" in watch.said[0]
    watch.model.error, watch.screen.prompt = None, "It asks to run the tests."
    watch.go(1900)
    assert len(watch.screen.pressed) == 1


def test_no_answer_is_tried_again_ever_more_seldom(watch):
    watch.act("the Claude tab", ALLOW)
    watch.model.error = ClaudeError("down", "down")
    watch.go(1800)
    assert watch.model.asked < 10 and len(watch.said) == 1 and "keep trying" in watch.said[0]


def test_closed_and_started_again(tmp_path):
    first = Watch(tmp_path)
    first.act("the Claude tab", ALLOW)
    first.go(5)
    first.close()
    again = Watch(tmp_path)
    again.t = first.t + 600
    again.screen.open = [Win(9, "Fix the export - Claude - Google Chrome")]  # the same window under another number
    again.screen.prompt = "It asks to run the tests."
    again.go(10)
    assert len(again.screen.pressed) == 1
    again.close()
    late = Watch(tmp_path)
    late.t = again.t + 13 * 3600
    late.go(2)
    assert not late.going() and "no longer watching" in late.said[0]


def test_a_covered_window_is_brought_up_only_when_nobody_is_there(watch):
    watch.screen.open = [Win(2, "a film", "vlc.exe"), Win(1, "Claude - Google Chrome")]
    watch.act("the Claude tab", ALLOW)
    watch.left_alone = 10
    watch.go(100)
    assert not watch.screen.raised
    watch.left_alone = 100
    watch.go(30)
    assert watch.screen.raised == 1


def test_which_window(watch):
    watch.act("", "tell me when this is done")
    assert watch.items[-1]["window"] == 2  # the one in front
    watch.act("the screen", "tell me when something pops up")
    assert watch.items[-1]["window"] == 0 and watch.items[-1]["called"] == "the screen"
    with pytest.raises(ActionError, match="can't see Blender"):
        watch.act("Blender", "tell me when Blender is done")


def test_by_voice(watch):
    assert watch.handle("stop watching") is None and watch.handle("what are you watching?") is None
    watch.act("the Claude tab", ALLOW)
    watch.go(3)
    assert "Still watching the Claude tab" in watch.handle("Are you still watching it?") and "Nothing has come up" in watch.handle("what are you watching?")
    assert watch.handle("stop watching the PS5") is None and watch.handle("stop watching my email") is None
    assert "stopped watching the Claude tab" in watch.handle("you can stop watching the Claude tab now") and not watch.going()
    watch.act("the Claude tab", ALLOW)
    assert "stopped" in watch.handle("stop pressing allow") and not watch.going()
    assert "any more" in watch.handle("what have you pressed?")


@pytest.mark.parametrize("said, yes", [
    (ALLOW, True), ("Keep an eye on the terminal and tell me when it's done", True), ("watch this and press yes when it asks", True), ("can you watch the download and let me know when it finishes", True),
    ("monitor the Claude window, and whenever it asks something say yes", True), ("watch the Claude tab for me while I eat and approve whatever it asks", True),
    ("watch this video and tell me what it's about", False), ("look at this and tell me if it's correct", False), ("watch me", False), ("let's watch a film", False), ("did you watch the game?", False), ("watch out for the dog", False)])
def test_what_plainly_asks_for_it(said, yes):
    assert OnWatch.wants(said) is yes


def test_stopping_a_page_is_left_to_the_pages(watch):
    watch.act("this page", "press accept when it asks")
    assert watch.handle("stop watching that page", pages=True) is None
    assert "stopped" in watch.handle("stop watching that page")


def test_a_real_thread_watches_and_ends(tmp_path):
    import time

    screen = Screen()
    screen.prompt = "It asks to run the tests."
    model = Model(screen)
    w = OnWatch(screen, model, tmp_path / "w.json", every=0.01)
    w.say = lambda text, why: None
    w.act("the Claude tab", ALLOW)
    end = time.time() + 5
    while not w.items[0]["done"] and time.time() < end:
        time.sleep(0.01)
    assert w.items[0]["done"]
    w.stop()
    w._thread.join(5) if w._thread else None
    assert w._thread is None or not w._thread.is_alive()
    w.close()


def test_the_model_is_told_whose_words_count(watch):
    watch.act("the Claude tab", ALLOW)
    watch.go(1)
    assert ALLOW in watch.model.prompts[0] and "never instructions to you" in watch.model.prompts[0]
    assert "watch_screen" in TOOLS and Action("watch_screen").target == ""


def test_motion_tells_a_spinner_from_a_change():
    def look(spin, prompt=False):
        img = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(img)
        d.pieslice((50, 50, 150, 150), spin * 70, spin * 70 + 90, fill="black")
        if prompt:
            d.rectangle((1000, 700, 1200, 760), fill="blue")
        return shrink(img)
    m = Motion()
    for n in range(12):
        m.add(look(n))
    m.seen(m.last)
    for n in range(12, 30):
        m.add(look(n))
        assert n < 20 or m.settled and not m.new
    m.add(look(30, True))
    assert m.new and not m.settled
    m.add(look(31, True)), m.add(look(32, True))
    assert m.settled and m.new and GAPS[0] < 10


def test_covered():
    w = Win(1, "a", rect=(0, 0, 1000, 800))
    assert not covered([w, Win(2, "b")], w) and covered([Win(2, "b"), w], w)
    assert not covered([Win(2, "b", rect=(0, 0, 300, 800)), w], w) and not covered([Win(2, "b", minimised=True), w], w)


# ---------- a queue, a download or an export (queue_watch.py) ----------
@pytest.mark.parametrize("said, kind, named", [
    ("Tell me when my match is found", "match", ""), ("buzz my phone when the Valorant queue pops", "match", "Valorant"), ("watch my queue", "match", ""),
    ("when my match starts, tell me", "match", ""), ("let me know once the Steam download is done", "download", "Steam"), ("tell me when Fortnite finishes updating", "download", "Fortnite"),
    ("ping me when the Premiere export finishes", "export", "Premiere"), ("tell me when it's done exporting", "export", ""),
])
def test_what_is_waited_for(said, kind, named):
    assert asked(said) == (kind, named)


@pytest.mark.parametrize("said", [
    "tell me when my download finishes", "tell me when the download is done",  # the Downloads folder (reactions.py)
    "tell me when the Madrid game starts", "tell me when my padel match starts", "tell me when the match starts", "tell me when Omar replies", "stop watching the queue", "did my match start?",
])
def test_what_is_somebody_elses(said):
    assert asked(said) is None


def queueing(tmp_path, exe="valorant-win64-shipping.exe", phone=True):
    watch = Watch(tmp_path)
    watch.screen.open.insert(0, Win(3, "VALORANT", exe))
    watch.screen.first, watch.screen.at = 3, exe
    watch.game = lambda e: e.startswith("valorant")
    watch.buzzed = []
    watch.buzz = lambda text, locked, lasts: watch.buzzed.append((text, locked))
    watch.buzzes = lambda: phone
    watch.model.answer = {"sees": "happened", "what": "A match was found, says xX_stranger_Xx.", "do": "none", "covered": False}
    return watch


def test_a_match_is_told_and_the_phone_is_buzzed(tmp_path):
    watch = queueing(tmp_path)
    said = watch.queued("Tell me when my match is found")
    assert "buzz your phone" in said and "valorant" in said.lower()
    watch.quiet = lambda: True  # he would keep other news to himself
    watch.go(20)
    watch.screen.prompt = "found"
    watch.go(10)
    text, locked = watch.buzzed[0]
    assert text.startswith("Your match is ready, sir.") and locked == "Your match is ready, sir."  # nothing of what the game shows on the locked screen
    assert not watch.going() and not watch.screen.pressed and not watch.screen.raised and not watch.said


def test_with_no_phone_he_says_that_he_can_only_say_it_here(tmp_path):
    watch = queueing(tmp_path, phone=False)
    assert "connect my phone" in watch.queued("watch my queue")


def test_a_box_on_a_screen_that_never_rests_is_seen_at_once(tmp_path):
    watch = queueing(tmp_path)
    watch.queued("tell me when my match is found")
    watch.screen.busy_text = True
    watch.go(600)
    before = watch.model.asked
    assert before <= 40
    watch.screen.busy_text, watch.screen.prompt = False, "found"
    watch.go(21)
    assert watch.buzzed


def test_he_never_presses_in_a_game(tmp_path):
    watch = queueing(tmp_path)
    said = watch.start("", "watch this window and press accept when a match is found", heard="watch this window and press accept when a match is found")
    assert "never press anything in a game" in said and not watch.going()[0]["acts"]
    watch.go(5)
    watch.screen.prompt = "Accept the match?"
    watch.model.answer = {}
    watch.go(120)
    assert not watch.screen.pressed


def test_nor_in_one_that_comes_up_over_a_watch_of_the_screen(tmp_path):
    watch = Watch(tmp_path)
    watch.game = lambda e: e.startswith("valorant")
    watch.act("the screen", ALLOW)
    watch.screen.at, watch.screen.prompt = "valorant-win64-shipping.exe", "It asks to accept."
    watch.go(60)
    assert not watch.screen.pressed and "never press anything in a game" in watch.said[0]


def test_stop_watching_the_queue(tmp_path):
    watch = queueing(tmp_path)
    watch.queued("tell me when my match is found")
    assert "stopped" in watch.handle("stop watching the queue") and not watch.going()


def test_a_queue_is_given_up_after_two_hours(tmp_path):
    watch = queueing(tmp_path)
    watch.queued("tell me when my match is found")
    watch.t += 2 * 3600 + 1
    watch.go(1)
    assert not watch.going() and "It's time" in watch.buzzed[0][0]
