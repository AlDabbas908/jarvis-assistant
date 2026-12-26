"""The house party protocol: every screen, the lights and the music, and all of it back as it was. Nothing real is touched."""
import contextlib
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
import together
from test_follow import Page, let_in, until
from test_other_computer import world  # noqa: F401  (a PC and a Mac that are linked)
from test_phone import line

from jarvis import house_party as hp
from jarvis import nowplaying
from jarvis.actions.pc import ActionError
from jarvis.follow import Follow
from jarvis.house_party import HouseParty, asked
from jarvis.hud import EventBus
from jarvis.hud.easy import Easy
from jarvis.hud.stage import Stage
from jarvis.lights import Lights, Open
from tests.fake_open_rgb import FakeOpenRGB


class PC:
    def __init__(self):
        self.playing, self.did, self.mine, self.fails, self.gate = False, [], [], "", threading.Event()
        self.gate.set()

    def locked(self):
        return False

    def spotify_playing(self):
        return self.playing

    def spotify_playlists(self):
        return self.mine

    def play_music(self, what):
        assert self.gate.wait(5)
        if self.fails:
            raise ActionError(self.fails)
        self.did.append(what)
        self.playing = True

    def media(self, what):
        self.did.append(what)
        self.playing = what != "pause"


class Window:
    def __init__(self, full=False, away=False):
        self.full, self.away, self.did = full, away, []

    def mine(self):
        return True

    def fill(self, on):
        self.full = on
        self.did.append("full" if on else "window")
        return True

    def unfill(self):
        return self.full and self.fill(False)

    def move(self, what):
        self.did.append(what)
        return True


class Hold:
    held = False

    def _hold(self, minutes):
        self.held = True

    def _let_go(self):
        self.held = False


class Switch:
    def __init__(self, now="off", here=True):
        self.now, self.here = now, here

    def there(self):
        return self.here

    def state(self):
        return self.now

    def set(self, how):
        self.now = how


@pytest.fixture
def make(monkeypatch, tmp_path):
    monkeypatch.setattr(nowplaying, "now_playing", lambda: None)
    made = []

    def one(window=None, lights=None, phone=None, other=None, **named):
        bus = EventBus()
        bus.subscribe()  # his window is open
        window = window or Window()
        stage = Stage(bus, window=window.move)
        stage.own_window, stage.easy = window, Easy(bus)
        brain = SimpleNamespace(stage=stage, gaming=None, phone=phone, other=other, own_sound=None, follow=phone.follow if phone else Follow(None), actions=SimpleNamespace(pc=PC(), lights=lights))
        h = HouseParty(brain, tmp_path / "party.json", awake=Hold(), **named)
        h.said, h.window, h.pc, h.stage = [], window, brain.actions.pc, stage
        h.tell = h.said.append
        made.append(h)
        return h
    yield one
    for h in made:
        h.close()


def settled(h):
    """What was begun in the background is through."""
    until(lambda: not any(t.name == "house party" for t in threading.enumerate()))


# ---------- what is meant ----------
@pytest.mark.parametrize("said", ["House party protocol", "Hey Jarvis, house party protocol!", "Activate the house party protocol, please.", "initiate house party protocol", "engage the house party protocol on every screen",
                                  "Start the house party", "house party mode", "it's time for the house party protocol", "Jarvis, let's do the house party protocol"])
def test_the_ways_of_starting_it(said):
    assert asked(said) == "start"


@pytest.mark.parametrize("said", ["End the house party", "house party over", "the house party's over", "stop the house party protocol please", "Shut down the house party protocol"])
def test_the_ways_of_ending_it(said):
    assert asked(said) == asked(said, on=True) == "end"


@pytest.mark.parametrize("said", ["Party's over", "the party’s over", "stop the party", "party mode off", "stand down", "everyone go home"])
def test_with_one_on_the_party_is_that_one(said):
    assert asked(said) is None and asked(said, on=True) == "end"


@pytest.mark.parametrize("said", ["party mode", "throw a house party on Friday", "help me plan a house party", "what is the house party protocol?", "play House Party", "message Omar house party protocol", "remind me about the house party",
                                  "don't start the house party", "when is the house party", "party playlist", "the party's over at 9"])
def test_what_is_about_something_else(said):
    assert asked(said) is None and asked(said, on=True) is None


# ---------- this computer ----------
def test_everything_comes_up_and_goes_back_as_it_was(make):
    h = make(window=Window(away=True), lights=Lights(Switch("off")))
    before = h.stage.snapshot()
    assert h.handle("house party protocol") == "House party protocol, sir. My screen, your lights and some music are coming on."
    settled(h)
    assert h.on and h.stage.party and h.stage.house == [{"name": "this PC", "state": "on"}]
    assert h.window.did == ["front", "full"] and h.awake.held and h.pc.did == ["party mix"]
    until(lambda: h.brain.actions.lights.switcher.now == "on")
    assert "already" in h.handle("house party protocol")
    assert "putting everything back" in h.handle("party's over")
    settled(h)
    until(lambda: h.brain.actions.lights.switcher.now == "off")
    assert h.stage.snapshot() == before and h.window.did[2:] == ["window", "minimise"] and h.pc.did[-1] == "pause" and not h.awake.held
    assert h.said == [] and h.handle("party's over") is None and "no house party" in h.handle("end the house party")


def test_what_was_so_already_stays(make):
    h = make(window=Window(full=True), lights=Lights(Switch("on")))
    h.stage.party_mode(True)
    h.pc.playing = True
    h.start(), settled(h), h.end(), settled(h)
    assert h.stage.party and h.window.did == ["front"] and h.pc.did == [] and h.pc.playing and h.brain.actions.lights.switcher.now == "on"


def test_a_panel_view_the_user_went_back_to_is_kept(make):
    h = make()
    h.stage.party_mode(True)
    h.start()
    h.stage.party_mode(False)  # Escape on the page
    h.end()
    assert not h.stage.party


@pytest.mark.parametrize("play, mine, on", [("AC/DC", ["Party 2026"], "AC/DC"), ("", ["Gym", "Party 2026"], "Party 2026 playlist"), ("", ["Gym"], "party mix")])
def test_which_music(make, play, mine, on):
    h = make(music=play)
    h.pc.mine = mine
    h.start(), settled(h)
    assert h.pc.did == [on]


def test_other_sound_is_not_played_over(make, monkeypatch):
    monkeypatch.setattr(nowplaying, "now_playing", lambda: nowplaying.Track("A lecture", app="Chrome"))
    h = make()
    h.start(), settled(h)
    assert h.pc.did == []


def test_no_music_is_said_and_the_rest_goes_on(make):
    h = make()
    h.pc.fails = "Spotify didn't open."
    h.start(), settled(h)
    assert h.said == ["The party's on, sir, but there's no music. Spotify didn't open."] and h.on


def test_ended_while_the_music_is_still_starting(make):
    h = make()
    h.pc.gate.clear()
    h.start()
    until(lambda: h.awake.held)
    h.end()
    h.pc.gate.set()
    settled(h)
    assert not h.pc.playing and not h.awake.held and h.said == []


def test_not_over_a_game_or_a_show(make):
    h = make()
    h.brain.gaming = SimpleNamespace(playing="Rocket League")
    assert "Rocket League" in h.handle("house party protocol") and not h.on
    with pytest.raises(hp.CantDo):
        h.from_there(True)


# ---------- lights of any make ----------
def test_the_lights_go_slowly_round_the_colours_and_back(make, tmp_path):
    with contextlib.closing(FakeOpenRGB()) as fake:
        ways = Lights(Switch(here=False), other=Open(tmp_path / "lights.json", fake.port))
        assert ways.ready()
        look = lambda: ways.other._change(lambda talk, d: True)[0]
        h, was = make(lights=ways), look()
        h.start(), settled(h)
        now = look()
        assert now != was and not any("flash" in d["mode"].lower() or "strobe" in d["mode"].lower() for d in now)
        assert h.file.exists()
        h.end(), settled(h)
        assert look() == was and not h.file.exists()

        h.stage.easy._now["movement"] = "less"  # one colour that stands still
        h.start(), settled(h)
        assert {d["mode"].lower() for d in look()} <= {"direct", "static", "custom"} | {d["mode"].lower() for d in was}
        ways.change("colour", "red")            # and what the user changes in between is theirs
        red = look()
        h.end(), settled(h)
        assert look() == red and "Everything but your lights" in h.said[-1]


def test_lights_left_on_by_a_crash_go_back_at_the_next_start(make, tmp_path):
    with contextlib.closing(FakeOpenRGB()) as fake:
        ways = Lights(Switch(here=False), other=Open(tmp_path / "lights.json", fake.port))
        assert ways.ready()
        look = lambda: ways.other._change(lambda talk, d: True)[0]
        h, was = make(lights=ways), look()
        h.start(), settled(h)
        h.party = None  # gone, with nothing put back
        again = make(lights=ways)
        again.mend()
        assert look() == was and not again.file.exists()


# ---------- the other computer ----------
def test_the_other_computer_joins_in_and_plays_nothing(make, world):  # noqa: F811
    here, there = make(other=world.pc.other), make()
    world.mac.other.party_here = there.from_there
    assert here.handle("house party protocol") == "House party protocol, sir. I'm waking your Mac, with some music."
    settled(here)
    assert there.on and there.stage.party and there.pc.did == [] and here.stage.house == [{"name": "this PC", "state": "on"}, {"name": "Mac", "state": "on"}]
    here.handle("party's over"), settled(here)
    assert not there.on and not there.stage.party and here.said == [] and world.pc.news == []


def test_one_that_is_off_is_said_to_be(make, world):  # noqa: F811
    world.on["mac"] = False
    h = make(other=world.pc.other)
    h.start(), settled(h)
    assert h.stage.house[1] == {"name": "Mac", "state": "no"} and len(h.said) == 1 and "not on your Mac" in h.said[0] and "off, asleep" in h.said[0]
    h.end(), settled(h)
    assert len(h.said) == 1


def test_one_that_cannot_be_told_it_is_over_is_told_later(make, world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(hp, "TRY_AGAIN", .05)
    here, there = make(other=world.pc.other), make()
    world.mac.other.party_here = there.from_there
    here.start(), settled(here)
    world.on["mac"] = False
    here.end()
    until(lambda: here.said)
    assert "still going on your Mac" in here.said[0] and there.on
    world.on["mac"] = True
    until(lambda: not there.on)


# ---------- phones and iPads ----------
def test_an_open_page_lights_up_and_a_shut_one_gets_an_alert(make, tmp_path):
    p = line(tmp_path)
    try:
        p.stage, p.follow, p.sent = Stage(EventBus()), Follow(p), []
        p.alerts.send = lambda text, short="", lasts=0, to=None, counts=True: p.sent.append((short, [x["name"] for x in to])) or True
        shut = Page(p, let_in(p))
        shut.shut()
        next(x for x in p.phones if x["key"] == shut.mark)["push"] = {"to": "x"}
        h = make(phone=p)
        p.house = h
        page = Page(p, let_in(p, pad=True))  # one from before this knew of parties hears of it by and by
        key = page.head["Authorization"].split()[1]
        assert h.handle("house party protocol") == "House party protocol, sir. I'm waking your iPad and your iPhone, with some music."
        settled(h)
        assert p.sent == [("House party protocol, sir. Tap to join in.", ["iPhone"])]
        assert {s["name"]: s["state"] for s in h.stage.house} == {"this PC": "on", "iPad": "on", "iPhone": "asked"}
        assert p.near(key, p.follow.n, p._n, 0)["party"] == {"id": 1, "on": True}   # answered at once
        h.joined(shut.mark)
        assert h.stage.house[-1]["state"] == "on"
        got = []
        waits = threading.Thread(target=lambda: got.append(p.near(key, p.follow.n, p._n, 1)))
        waits.start()
        h.end()
        waits.join(3)
        assert got[0]["party"] == {"id": 2, "on": False}
    finally:
        p.close()


# ---------- with all the rest of him ----------
def test_by_voice_with_undo(tmp_path, monkeypatch):
    brain, _ = together.everything(tmp_path, monkeypatch)
    h = brain.house_party
    monkeypatch.setattr(h, "_begin", lambda *a: None)
    say = lambda text: brain.instant(text)
    assert say("party mode") and say("house party protocol").details["local"] == "house_party" and h.on
    assert say("undo that") and not h.on and brain.stage.party  # as it was before
    assert say("house party protocol") and say("stop the party").details["local"] == "house_party" and not h.on and brain.stage.party
    assert say("stop the party").details["local"] == "display" and not brain.stage.party


def test_the_pages_are_well_formed():
    static = Path(hp.__file__).parent / "hud/static"
    for name in ("house_party.js", "phone/party.js"):
        subprocess.run(["node", "--check", str(static / name)], check=True, timeout=30)
    for name in ("house_party.css", "phone/party.css"):
        assert "prefers-reduced-motion" in (static / name).read_text(encoding="utf-8")
