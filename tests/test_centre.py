"""The command centre: his window as a wall of live panels, moved by voice (jarvis/centre.py)."""
import json
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from jarvis.actions.windows import screen_of
from jarvis import centre
from jarvis.centre import USUAL, Centre
from jarvis.hud import EventBus
from jarvis.hud.stage import Stage
from test_actions import runner
from test_workspaces import LEFT, RIGHT, Desk, make as workspaces


class Window:
    """His app window, with nothing real behind it."""

    def __init__(self, desk, there=True):
        self.desk, self.there, self.full, self.fullscreen, self.due, self.url, self.calls = desk, there, False, True, False, "http://127.0.0.1:7777/", []

    def mine(self): return self.there

    def fill(self, on):
        self.calls.append(("fill", on))
        w = self.desk.get(self.desk.own().id)
        w.rect, self.full = self.desk.on(w).full, True
        return True

    def unfill(self):
        self.calls.append(("unfill",))
        was, self.full = self.full, False
        return was


class Desktop(Desk):
    def on(self, w):
        return screen_of(w, self._screens)


def wall(tmp_path, screens=(LEFT, RIGHT), rect=(200, 100, 1000, 700), there=True, own=None):
    desk = Desktop(screens)
    desk.add("msedge.exe", "Jarvis", rect)
    stage = Stage(EventBus())
    c = Centre(stage, tmp_path / ".jarvis_centre.json")
    stage.centre = c
    c.workspaces = workspaces(tmp_path)[0]
    c.workspaces.desktop = desk
    c.window, c.own_monitor = Window(desk, there), own
    return c, stage, desk


def until(true, seconds=3):
    end = time.time() + seconds
    while time.time() < end and not true():
        time.sleep(0.02)
    assert true()


# ---------- opening it ----------
@pytest.mark.parametrize("said", ["Open my command centre", "Command center", "Jarvis, command centre please", "Show me the command centre", "Turn on the command centre", "Be my command centre",
                                  "Bring up the control room", "Open the command centre on my other monitor", "Turn my second monitor into a command centre", "Make my other screen a command centre"])
def test_opened_by_voice_on_the_other_monitor(tmp_path, said):
    c, stage, desk = wall(tmp_path)
    assert "up on your" in stage.command(said)
    assert c.on and desk.own().rect == RIGHT.full, "the one that isn't the main one"
    assert stage.snapshot()["centre"]["left"] == ["day", "weather"]


@pytest.mark.parametrize("said", ["Mission mode", "Open the control centre", "What is a command centre?", "Open Command Prompt", "Show me the control panel", "Open my calendar", "Command and conquer"])
def test_not_opened_by_other_requests(tmp_path, said):
    c, stage, _ = wall(tmp_path)
    stage.command(said)
    assert not c.on


def test_a_monitor_that_is_named(tmp_path):
    c, stage, desk = wall(tmp_path)
    stage.command("Open my command centre on the right monitor")
    assert desk.own().rect == RIGHT.full
    stage.command("Put the command centre on my left screen")
    assert desk.own().rect == LEFT.full


def test_his_own_monitor_comes_first(tmp_path):
    main = next(s for s in (LEFT, RIGHT) if s.main)
    c, stage, desk = wall(tmp_path, own=SimpleNamespace(screen=lambda screens: main))
    stage.command("Open my command centre")
    assert desk.on(desk.own()).main


def test_with_one_monitor_it_is_there(tmp_path):
    main = next(s for s in (LEFT, RIGHT) if s.main)
    c, stage, desk = wall(tmp_path, screens=(main,))
    assert "up" in stage.command("Open my command centre")
    assert desk.own().rect == main.full


def test_a_game_there_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(centre, "FREE_SECONDS", 0.05)
    c, stage, desk = wall(tmp_path)
    spare = next(s for s in (LEFT, RIGHT) if not s.main)
    game = desk.add("game.exe", "A game", spare.full)
    desk.add("chrome.exe", "In front, on the main one")
    said = stage.command("Open my command centre")
    assert "leave it alone" in said and c.on
    time.sleep(0.2)
    assert desk.own().rect == (200, 100, 1000, 700) and not c.window.calls
    desk.all.remove(game)
    until(lambda: desk.own().rect == spare.full)
    stage.command("Close the command centre")
    until(lambda: desk.own().rect != spare.full)


def test_closing_never_covers_a_game(tmp_path):
    c, stage, desk = wall(tmp_path)
    stage.command("Open my command centre")
    desk.add("game.exe", "A game", LEFT.full)
    stage.command("Close the command centre")
    time.sleep(0.2)
    assert desk.own().rect == RIGHT.full


def test_a_window_that_will_not_move(tmp_path):
    c, stage, desk = wall(tmp_path)
    desk.broken.add(desk.own().id)
    assert "won't let me" in stage.command("Open my command centre") and not c.on and c.was is None
    desk.screens = lambda: 1 / 0
    assert "up" in stage.command("Open my command centre") and c.on, "it is laid out where his window is"


def test_where_his_window_cannot_be_moved(tmp_path):
    """A browser tab, or a Mac: the wall is laid out where it is."""
    c, stage, desk = wall(tmp_path, there=False)
    c.window.url = ""
    assert "up" in stage.command("Open my command centre") and c.on
    assert "Drag it" in stage.command("Open my command centre on the left monitor")


def test_a_closed_window_is_opened(tmp_path):
    c, stage, desk = wall(tmp_path, there=False)
    def reopen():
        c.window.there = c.window.full = True
    c.reopen = reopen
    assert "opening" in stage.command("Open my command centre")
    until(lambda: desk.own().rect != (200, 100, 1000, 700))
    assert not desk.on(desk.own()).main


def test_closing_puts_his_window_back(tmp_path):
    c, stage, desk = wall(tmp_path)
    before = desk.own().rect
    stage.command("Open my command centre")
    assert desk.own().rect != before
    assert stage.command("Close the command centre") == "Back to normal."
    assert stage.snapshot()["centre"] is None and c.data() is None
    until(lambda: desk.own().rect != RIGHT.full and desk.own().rect != LEFT.full)
    assert all(abs(a - b) <= 2 for a, b in zip(desk.own().rect, before))
    assert "isn't up" in stage.command("Close the command centre")


def test_a_window_the_user_moved_stays(tmp_path):
    c, stage, desk = wall(tmp_path)
    stage.command("Open my command centre")
    main = next(s for s in (LEFT, RIGHT) if s.main)
    here = (main.work[0] + 50, 60, main.work[0] + 600, 500)
    desk.get(desk.own().id).rect = here
    stage.command("Close the command centre")
    time.sleep(0.2)
    assert desk.own().rect == here


def test_it_is_there_after_a_restart(tmp_path):
    c, stage, desk = wall(tmp_path)
    stage.command("Open my command centre")
    stage.command("Move the music to the top left")
    spare = desk.on(desk.own())
    again, stage2, desk2 = wall(tmp_path)
    assert again.on and again.places["left"][0] == "music"
    again.window.full = True
    again.begin()
    until(lambda: desk2.own().rect == spare.full)


def test_a_broken_file_is_no_trouble(tmp_path):
    (tmp_path / ".jarvis_centre.json").write_text('{"on": 1, "places": {"left": ["music", "music", "nonsense", 3], "right": 7}}')
    try:
        c, _, _ = wall(tmp_path)
    except TypeError:
        pytest.fail("the file broke it")
    (tmp_path / ".jarvis_centre.json").write_text("{nonsense")
    c, _, _ = wall(tmp_path)
    assert not c.on and c.places == USUAL


# ---------- moving the panels ----------
@pytest.mark.parametrize("said, column, want", [
    ("Move the music to the left", "left", ["day", "weather", "music"]),
    ("Put my music on the left side", "left", ["day", "weather", "music"]),
    ("Move the music to the top left", "left", ["music", "day", "weather"]),
    ("Put the weather at the bottom right", "right", ["messages", "music", "weather"]),
    ("Music panel on the left", "left", ["day", "weather", "music"]),
    ("Please move the music to the left", "left", ["day", "weather", "music"]),
    ("Can you move the music to the left?", "left", ["day", "weather", "music"]),
    ("Put WhatsApp on the left of the wall", "left", ["day", "weather", "messages"]),
    ("Move the music to the left and the weather to the right", "left", ["day", "music"]),
    ("Get rid of the weather", "left", ["day"]),
    ("Take the weather away", "left", ["day"]),
    ("Add the reminders", "left", ["day", "weather", "reminders"]),
    ("Swap left and right", "left", ["messages", "music"]),
    ("Move my calendar panel to the middle", "middle", ["jobs", "day"]),
    ("Move the weather up", "left", ["weather", "day"]),
    ("Move the weather right", "middle", ["jobs", "weather"]),
    ("Put the music above the messages", "right", ["music", "messages"]),
    ("Put the weather under the messages", "right", ["messages", "weather", "music"]),
    ("Swap the music and my day", "left", ["music", "weather"]),
    ("Swap the sides", "left", ["messages", "music"]),
    ("Take the music off the wall", "right", ["messages"]),
    ("Hide the music", "right", ["messages"]),
    ("Remove the weather panel", "left", ["day"]),
    ("Add my reminders to the wall", "left", ["day", "weather", "reminders"]),
    ("Put the system stats on the left", "left", ["day", "weather", "system"]),
    ("Move the music and the messages to the left", "left", ["day", "weather", "music", "messages"]),
    ("Move the music to the left and make the weather bigger", "left", ["day", "weather", "music"]),
    ("Swap the music and my day and make the weather bigger", "left", ["music", "weather"]),
])
def test_moved_by_voice(tmp_path, said, column, want):
    c, stage, _ = wall(tmp_path)
    stage.command("Open my command centre")
    assert stage.command(said)
    assert c.places[column] == want
    everything = [p for v in c.places.values() for p in v]
    assert len(everything) == len(set(everything))


def test_size_and_reset(tmp_path):
    c, stage, _ = wall(tmp_path)
    stage.command("Open my command centre")
    assert stage.command("Make the music bigger") == "Bigger." and "music" in c.shown()["big"]
    assert "as big" in stage.command("Make the music bigger")
    assert stage.command("Shrink the messages") == "Smaller." and "messages" not in c.shown()["big"]
    stage.command("Hide the day")
    stage.command("Reset the wall")
    assert c.places == USUAL and c.shown()["big"] == ["day", "messages"]


@pytest.mark.parametrize("said", ["Remove my reminders", "Clear my reminders", "Open my mail", "Put Spotify on the left", "Play some music", "What's the weather?", "Show me my messages", "Move my padel to six",
                                  "Move the meeting to the left", "Close the music", "Make the music louder", "Make the text bigger", "Put on some music", "Show my reminders",
                                  "Move WhatsApp to the right", "Put my mail on the right", "Move my calendar to the left", "Hide WhatsApp", "Hide work", "Move the music to the left and WhatsApp to the right",
                                  "Put it back to normal", "Put everything back to normal", "Set it to normal", "Bring the music down", "Put the music up", "Weather in the centre", "Timer on the left", "Hide the words",
                                  "Hide the text", "Make it bigger", "Add the song", "Move it to the left", "Please open my mail",
                                  "Move the music to the left and email Omar", "Open my calendar", "Take my day off", "Get my messages", "Drop the weather", "What's on my calendar today?"])
def test_other_requests_are_left_alone(tmp_path, said):
    from jarvis.personality import normalize
    c, stage, _ = wall(tmp_path)
    stage.command("Open my command centre")
    assert c.command(normalize(said)) is None
    assert c.places == USUAL


def test_what_was_just_moved_is_it(tmp_path):
    c, stage, _ = wall(tmp_path)
    c.clock = lambda: 1000.0
    stage.command("Open my command centre")
    assert stage.command("Move the music to the top left and make it bigger") == "The music is at the top left. Bigger."
    assert c.places["left"][0] == "music" and "music" in c.big
    assert stage.command("Move it to the right") and c.places["right"] == ["messages", "music"]
    assert stage.command("Put it back") == "As it was." and c.places["left"][0] == "music"
    assert stage.command("Make the messages smaller and the weather bigger") and "weather" in c.big and "messages" not in c.big
    c.clock = lambda: 2000.0
    assert c.command("make it bigger") is None and c.command("put it back") is None, "by now it is something else"


@pytest.mark.parametrize("said, there", [("Move the wall to the left monitor", True), ("Put the command centre on monitor 1", True), ("Close the wall", False), ("Hide the wall", False), ("Turn the command centre off", False)])
def test_the_wall_by_its_short_name(tmp_path, said, there):
    c, stage, desk = wall(tmp_path)
    assert c.command("close the wall") is None and c.command("move the wall to the left monitor") is None
    stage.command("Turn the command centre on")
    stage.command(said)
    assert c.on is there and (not there or desk.own().rect == LEFT.full)


def test_a_panel_added_by_its_size_is_shown(tmp_path):
    c, stage, _ = wall(tmp_path)
    stage.command("Open my command centre")
    q = stage.bus.subscribe()
    assert "on the wall" in stage.command("Make the conversation smaller") and c.has("talk") and q.qsize()


def test_the_panel_behind_does_not_come_up_instead(tmp_path):
    c, stage, _ = wall(tmp_path)
    stage.command("Open my command centre")
    stage.show("weather")
    stage.command("Take the weather off the wall")
    assert "weather" not in stage.snapshot()["panels"]


def test_a_change_that_makes_no_sense_opens_nothing(tmp_path):
    c, stage, _ = wall(tmp_path)
    for what in ("status", "close it", "move it to the left"):
        with pytest.raises(ValueError):
            c.act(what)
    assert not c.on and stage.act("centre make the weather bigger") and c.on and "weather" in c.big


def test_messages_that_were_watched_already_are_there_at_once(tmp_path):
    c, stage, _ = wall(tmp_path)
    alerts = SimpleNamespace(rows=[chat("Omar")], _wake=threading.Event())
    c.brain = SimpleNamespace(actions=SimpleNamespace(messages=SimpleNamespace(chats=SimpleNamespace(alerts=alerts)), outlook=None))
    stage.command("Open my command centre")
    assert [r["name"] for r in c.data()["messages"]["rows"]] == ["Omar"]


def test_nothing_moves_while_it_is_closed(tmp_path):
    c, stage, _ = wall(tmp_path)
    assert c.command("move the music to the left") is None and c.places == USUAL


@pytest.mark.parametrize("what, check", [
    ("on", lambda c: c.on), ("on left", lambda c: c.on), ("on other", lambda c: c.on), ("move the music to the left", lambda c: "music" in c.places["left"]),
    ("add the reminders to the wall", lambda c: c.has("reminders")), ("remove weather", lambda c: not c.has("weather")), ("make the weather bigger", lambda c: "weather" in c.big),
])
def test_the_models_own_way(tmp_path, what, check):
    c, stage, _ = wall(tmp_path)
    assert stage.act(f"centre {what}") and check(c)
    assert "command centre" in stage.about()
    stage.act("centre off")
    assert not c.on


def test_a_cross_is_clicked(tmp_path):
    c, stage, _ = wall(tmp_path)
    assert not c.take("music"), "it isn't up"
    stage.command("Open my command centre")
    assert c.take("music") and not c.has("music")
    assert not c.take("music") and not c.take("nonsense") and not c.take(["music"]) and not c.take(None)


# ---------- what is on it ----------
def chat(name, last="Are you coming?", unread=1, at="14:05", **more):
    return {"id": name, "name": name, "who": "", "group": False, "mine": False, "muted": False, "last": last, "unread": unread, "at": at, **more}


def test_unread_messages_and_emails(tmp_path):
    c, stage, _ = wall(tmp_path)
    assert not c.waiting(), "WhatsApp is only watched while they are shown"
    now = datetime.now().replace(hour=14, minute=30)
    outlook = SimpleNamespace(calls=[], unread_since=lambda since, most, launch: outlook.calls.append(launch) or [
        {"sender": "Ms Haddad", "subject": "Your commentary", "at": now}, {"sender": "A shop", "subject": "Sale", "at": now, "bulk": True}, {"sender": "Lina", "subject": "Photos", "at": now - timedelta(days=1)}])
    c.brain = SimpleNamespace(actions=SimpleNamespace(outlook=outlook))
    stage.command("Open my command centre")
    assert c.waiting()
    c.saw([chat("Omar", unread=2), chat("Physics", who="Sara", group=True, at="2:50 PM"), chat("Yusuf", unread=0), chat("Noisy", muted=True), chat("Mine", mine=True)])
    c.data()
    until(lambda: c.data()["messages"]["seen"] == ["WhatsApp", "Outlook"])
    m = c.data()["messages"]
    assert [r["name"] for r in m["rows"]] == ["Physics", "Ms Haddad", "Omar", "Lina"] and m["count"] == 4
    assert m["rows"][0]["who"] == "Sara" and m["rows"][2]["n"] == 2
    assert outlook.calls == [False], "Outlook isn't started for it, nor asked each second"
    stage.command("Hide what my messages say")
    assert not any("text" in r for r in c.data()["messages"]["rows"])
    stage.command("Take the messages off the wall")
    assert not c.waiting() and c.data()["messages"] is None
    kept = (tmp_path / ".jarvis_centre.json").read_text()
    assert "Omar" not in kept and "Haddad" not in kept


def test_what_came_is_not_in_the_event(tmp_path):
    c, stage, _ = wall(tmp_path)
    stage.command("Open my command centre")
    q = stage.bus.subscribe()
    c.saw([chat("Omar")])
    sent = [q.get_nowait() for _ in range(q.qsize())]
    assert "Omar" not in json.dumps(sent, default=str) and any("centre" in json.dumps(e, default=str) for e in sent)


def test_what_he_did_and_the_lessons(tmp_path):
    c, stage, _ = wall(tmp_path)
    now = datetime.now()
    deed = lambda what, when=now, small=False, undone=False: SimpleNamespace(what=what, when=when, small=small, undone=undone)
    c.brain = SimpleNamespace(
        deeds=SimpleNamespace(_lock=threading.Lock(), items=[deed("old", now - timedelta(days=2)), deed("sent Omar a message"), deed("small", small=True), deed("taken back", undone=True), deed("moved the dentist")]),
        needs=SimpleNamespace(_toddle=lambda: SimpleNamespace(lessons=lambda day, wait: [{"start": now, "end": now + timedelta(hours=1), "subject": "Physics", "room": None}])))
    stage.command("Open my command centre")
    d = c.data()
    assert [x["what"] for x in d["done"]] == ["Moved the dentist", "Sent Omar a message"]
    assert d["lessons"][0]["title"] == "Physics" and d["lessons"][0]["where"] == ""


def test_the_stars_do_not_push_the_wall_away(tmp_path):
    c, stage, _ = wall(tmp_path)
    stage.command("Open my command centre")
    assert "centre" in stage.snapshot() and stage.snapshot()["centre"]["words"] is True


# ---------- through the brain and the page ----------
def test_the_wall_and_the_windows_do_not_mix(tmp_path):
    """ "Put the music on the left" is the wall's while it is up, and Spotify's window when it isn't."""
    from jarvis.brain import Brain
    from jarvis.config import load_config
    c, stage, desk = wall(tmp_path)
    r = runner()
    b = Brain(load_config(), ask=lambda *a, **k: pytest.fail("no model is needed"), actions=r, claude=None)
    b.show_on(stage)
    c.workspaces = SimpleNamespace(desktop=desk, _pick=lambda *_: LEFT)
    assert "up" in b.instant("Open my command centre").text and c.on
    assert "left" in b.instant("Put the music on the left").text and "music" in c.places["left"]
    b.instant("Close the command centre")
    assert not c.on


def test_the_page_can_close_it_and_take_a_panel_off(tmp_path):
    from test_hud import CFG, _post

    from jarvis.hud import Hud

    hud = Hud(CFG, port=0)
    hud.centre.file, hud.centre.on = tmp_path / "centre.json", True
    hud.start(open_window=False)
    try:
        assert hud.lists()["centre"]["messages"]["rows"] == []
        assert _post(hud, "/api/centre", {"do": "hide", "panel": "music"}) == 200 and not hud.centre.has("music")
        assert _post(hud, "/api/centre", {"do": "close"}) == 200 and not hud.centre.on
        assert hud.lists()["centre"] is None
        hud.centre.on = hud.bus.showcase = True
        assert hud.lists()["centre"] is None, "the show for a friend has nothing of the user's on it"
    finally:
        hud.stop()
