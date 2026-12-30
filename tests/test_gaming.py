"""Game mode: noticing a game, what changes while it is on, and "what song is this?"."""
import json
import types

import pytest

from jarvis import games, gaming, main as jmain, nowplaying
from jarvis.brain import Brain
from jarvis.cache import ResponseCache
from jarvis.config import load_config
from jarvis.gaming import GameMode, make_gaming
from jarvis.nowplaying import Track, asked, pick_track, say, spotify_title
from jarvis.voice_in import Transcriber

STEAM = r"D:\SteamLibrary\steamapps\common"


# ---------- which programs are games ----------
@pytest.mark.parametrize("path, title, name", [
    (STEAM + r"\rocketleague\Binaries\Win64\RocketLeague.exe", "Rocket League (64-bit, DX11)", "Rocket League"),
    (STEAM + r"\HITMAN3\Retail\HITMAN3.exe", "", "HITMAN3"),
    (STEAM + r"\Stardew Valley\Stardew Valley.exe", "Stardew Valley", "Stardew Valley"),
    (r"C:\Riot Games\VALORANT\live\ShooterGame\Binaries\Win64\VALORANT-Win64-Shipping.exe", "VALORANT  ", "Valorant"),
    (r"C:\XboxGames\Forza Horizon 5\Content\ForzaHorizon5.exe", "", "Forza Horizon 5"),
    (r"C:\Program Files\Epic Games\Fall Guys\FallGuys_client_game.exe", "", "Fall Guys"),
    ("FortniteClient-Win64-Shipping.exe", "", "Fortnite"),  # anti-cheat hides the path
    (r"C:\Program Files\Java\jdk\bin\javaw.exe", "Minecraft 1.21.4", "Minecraft"),
    (r"C:\Program Files\Java\jdk\bin\javaw.exe", "Notes about Minecraft - IntelliJ IDEA", None),
    (r"C:\Riot Games\Riot Client\RiotClientServices.exe", "Riot Client", None),
    (r"C:\Program Files\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe", "", None),
    (STEAM + r"\wallpaper_engine\wallpaper64.exe", "", None),
    (STEAM + r"\SomeGame\UnityCrashHandler64.exe", "", None),
    (r"C:\Program Files\Google\Chrome\Application\chrome.exe", "Lofi beats - YouTube", None),
    (r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE", "", None),
    (r"C:\Windows\explorer.exe", "", None),
    (STEAM + r"\PCBuilding Simulator2\PCBS2.exe", "", "PC Building Simulator 2"),
    (STEAM + r"\DOOMThe Dark Ages\DOOMTheDarkAges.exe", "", "DOOM The Dark Ages"),
    (r"C:\Users\x\AppData\Roaming\PrismLauncher\java\java-runtime-delta\bin\javaw.exe", "", "Minecraft"),
    (STEAM + r"\Lossless Scaling\LosslessScaling.exe", "Lossless Scaling", None),
    (r"C:\Users\x\AppData\Local\Roblox\Versions\v1\RobloxStudioBeta.exe", "", None),
    ("", "", None),
])
def test_which_programs_are_games(path, title, name):
    assert games.game_name(path, title) == name


def test_games_windows_or_the_config_know_about():
    path = r"C:\Games\Odd\odd.exe"
    assert games.game_name(path, "Odd One") is None
    assert games.game_name(path, "Odd One", recognised={path.lower()}) == "Odd One"
    assert games.game_name(path, "", extra=["Odd"]) == "odd"
    assert games.game_name(STEAM + r"\Tool\tool.exe", never=["TOOL.exe"]) is None
    chrome = r"C:\chrome\chrome.exe"
    assert games.game_name(chrome, "", recognised={chrome.lower()}) is None  # Game Bar takes browsers for games


def test_a_program_being_built_or_roblox_studio_is_not_a_game_whatever_game_bar_says():
    for path in (r"D:\mine\target\release\mine.exe", r"C:\Roblox\RobloxStudioBeta.exe"):
        assert games.game_name(path, "Mine", recognised={path.lower()}) is None
    mine = r"D:\mine\target\release\mine.exe"
    assert games.game_name(mine, "Mine", recognised={mine.lower()}, extra=["mine.exe"]) == "Mine"


def test_never_raises_away_from_windows():
    if not games.IS_WINDOWS:
        assert games.running_game() is None and games.front_game() is None and nowplaying.now_playing() is None


# ---------- game mode starting and ending ----------
class World:
    def __init__(self):
        self.front, self.alive, self.now, self.song = None, True, 1000.0, None

    def mode(self, **kw):
        return GameMode("sir", look=lambda: self.front, alive=lambda pid: self.alive, clock=lambda: self.now,
                        song=lambda: self.song, **kw)


@pytest.fixture
def world():
    return World()


def start(world, g, name="Rocket League"):
    world.front = (name, 42)
    g.check()
    g.check()


def test_starts_on_the_second_sighting_and_ends_with_the_game(world):
    g, changes = world.mode(), []
    g.watch(changes.append)
    world.front = ("Rocket League", 42)
    g.check()
    assert g.playing is None  # might be a splash screen
    g.check()
    assert g.playing == "Rocket League"
    world.front = None  # alt-tabbed to Discord
    world.now += 60
    g.check()
    assert g.playing
    world.alive = False
    g.check()
    assert g.playing is None and changes == ["Rocket League", None]


def test_a_game_left_in_the_background_is_over_until_he_goes_back(world):
    g = world.mode()
    start(world, g)
    world.front = None
    world.now += gaming.AWAY + 1
    g.check()
    assert g.playing is None
    start(world, g)
    assert g.playing == "Rocket League"


def test_off_lasts_for_this_game_only(world):
    g = world.mode()
    start(world, g)
    assert "off" in g.handle("Jarvis, turn off game mode please.")
    g.check()
    g.check()
    assert g.playing is None
    world.front, world.alive = None, False
    g.check()
    world.alive = True
    start(world, g, "Valorant")
    assert g.playing == "Valorant"


def test_off_stays_off_when_they_leave_the_game_and_come_back(world):
    g = world.mode()
    start(world, g)
    g.handle("game mode off")
    g.check()
    world.front, world.alive = None, False
    g.check()
    world.alive = True
    start(world, g)
    assert g.playing is None  # it used to turn itself back on
    assert "Game mode on" in g.handle("turn game mode back on")
    g.check()
    assert g.playing


def test_told_that_it_turned_itself_back_on(world):
    g = world.mode()
    start(world, g)
    assert "turned it off" in g.handle("Game mode turned back on.")
    g.check()
    assert g.playing is None and "Game mode on" in g.handle("Game mode turned back on.")
    assert g.handle("is game mode on?") and g.handle("it turned on") is None


def test_on_by_voice_without_a_game_he_can_see(world):
    g = world.mode()
    assert "on" in g.handle("Game mode on.")
    g.check()
    assert g.playing == "your game" and "your game" not in g.rule()
    assert g.handle("Is game mode on?") == "Game mode is on."
    g.handle("stop game mode")
    g.check()
    assert g.playing is None


def test_a_failing_listener_does_not_stop_the_others(world, capsys):
    g, seen = world.mode(), []
    g.watch(lambda game: 1 / 0)
    g.watch(seen.append)
    start(world, g)
    assert seen == ["Rocket League"]


@pytest.mark.parametrize("said", ["open the game", "what's a good game", "tell me about game mode in Windows", "stop", "play a game",
                                  "what's the time", "turn on bluetooth"])
def test_other_requests_are_left_alone(world, said):
    assert world.mode().handle(said) is None


# ---------- news ----------
def test_news_waits_for_the_end_and_is_said_once(world):
    g, said = world.mode(), []
    g.say = said.append
    assert not g.hold("Not playing, so say it now.")
    start(world, g)
    assert g.hold("The Website project has answered. It's live.") and g.hold("The Physics project has answered.")
    world.alive, world.front = False, None
    g.check()
    assert said == ["While you were playing, sir: The Website project has answered. It's live. The Physics project has answered."]
    g.check()
    assert len(said) == 1


def test_what_did_i_miss(world):
    g = world.mode()
    assert g.handle("what did I miss?") is None  # not playing: an ordinary question
    start(world, g)
    assert g.handle("what did I miss?") == "Nothing, sir."
    g.hold("The Website project has answered.")
    assert "Website" in g.handle("Did I miss anything?")
    assert g.handle("what did I miss?") == "Nothing, sir."


def test_holding_for_other_modules(world, monkeypatch):
    monkeypatch.setattr(gaming, "_current", None)
    assert gaming.holding() is False
    g = world.mode()
    monkeypatch.setattr(gaming, "_current", g)
    assert gaming.holding() is False
    start(world, g)
    assert gaming.holding() is True
    g.hold_news = False
    assert gaming.holding() is False


class Speaker:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text if isinstance(text, str) else " ".join(text))


def make_brain(tmp_path=None, answer="A long answer."):
    prompts = []

    def ask(prompt, **kw):
        prompts.append(prompt)
        return answer
    cache = ResponseCache(tmp_path / "c.json", ttl_hours=24) if tmp_path else None
    brain = Brain(load_config(), ask=ask, actions=None, cache=cache)
    return brain, prompts


def test_timers_still_sound_but_projects_wait(world):
    brain, _ = make_brain()
    speaker = Speaker()
    announce = jmain.announcer(brain, speaker)
    announce("No game mode at all.", urgent=False)
    brain.gaming = world.mode()
    brain.gaming.say = announce
    announce("Not playing.", urgent=False)
    start(world, brain.gaming)
    announce("Time's up, sir.")
    announce("The Website project has answered.", urgent=False)
    assert speaker.said == ["No game mode at all.", "Not playing.", "Time's up, sir."]
    world.alive, world.front = False, None
    brain.gaming.check()
    assert speaker.said[-1] == "While you were playing, sir: The Website project has answered."


# ---------- short answers ----------
def test_answers_are_kept_short_and_not_remembered(world, tmp_path):
    brain, prompts = make_brain(tmp_path)
    brain.gaming = world.mode()
    brain.humour = 1.0
    chat = brain.fallback_decision
    start(world, brain.gaming)
    brain.answer("how does an aerial work", chat())
    assert "one short sentence" in prompts[-1] and "Rocket League" in prompts[-1] and "No jokes" in prompts[-1]
    assert brain.cache.get("how does an aerial work") is None
    world.alive, world.front = False, None
    brain.gaming.check()
    brain.answer("how does an aerial work", chat())
    assert "one short sentence" not in prompts[-1]
    assert brain.cache.get("how does an aerial work")


# ---------- speech recognition ----------
def test_speech_moves_off_the_graphics_card_and_back(monkeypatch):
    loads = []

    def load(self, device):
        loads.append(device)
        return types.SimpleNamespace(model=types.SimpleNamespace(device="cpu" if device == "cpu" else "cuda"))
    monkeypatch.setattr(Transcriber, "_load", load)
    t = Transcriber("small.en", "auto")
    t.off_gpu(False)  # nothing to undo
    t.off_gpu(True)
    t.off_gpu(True)
    assert t.device == "cpu" and t.model.model.device == "cpu"
    t.off_gpu(False)
    assert t.device == "auto" and t.model.model.device == "cuda"
    assert loads == ["auto", "cpu", "auto"]


def test_speech_already_on_the_processor_stays(monkeypatch):
    loads = []
    monkeypatch.setattr(Transcriber, "_load", lambda self, device: loads.append(device) or
                        types.SimpleNamespace(model=types.SimpleNamespace(device="cpu")))
    t = Transcriber("small.en", "auto")  # no graphics card: "auto" came out as the processor
    t.off_gpu(True)
    t.off_gpu(False)
    assert loads == ["auto"]


# ---------- the config ----------
def test_the_configs_lists_reach_everyone_who_looks_for_games(monkeypatch):
    monkeypatch.setattr(games, "also", ())
    monkeypatch.setattr(games, "not_games", ())
    cfg = load_config()
    cfg.raw["game_mode"] = {"enabled": False, "games": ["odd.exe"], "not_games": ["tool.exe"]}
    make_gaming(cfg)
    assert games.also == ("odd.exe",) and games.not_games == ("tool.exe",)


def test_on_without_a_config_section_and_off_when_told():
    cfg = load_config()
    del cfg.raw["game_mode"]
    g = make_gaming(cfg)
    assert g and g.short_replies and g.hold_news
    cfg.raw["game_mode"] = {"enabled": False}
    assert make_gaming(cfg) is None and gaming.holding() is False


# ---------- "what song is this?" ----------
@pytest.mark.parametrize("said", [
    "What song is this?", "Hey Jarvis, what song is this?", "what's this song", "What's this song called?", "what song is playing",
    "What song is playing right now?", "what's playing", "what is playing right now", "which song is this", "name this song",
    "what's the name of this song", "who sings this", "Who sings this song?", "who's this by", "who is this song by",
    "what am I listening to", "what track is this", "do you know what song this is", "tell me what song this is", "what's that song",
    "what is the song playing now", "bro what song is this", "who's the artist",
])
def test_asking_about_the_song(said):
    assert asked(said)


@pytest.mark.parametrize("said", [
    "play this song", "what's this", "which one is it", "what's the best song by Drake", "who made this", "what song should I play",
    "what's playing at the cinema", "skip this song", "who is this", "what is music", "who is singing at the concert tonight",
    "what song is this and add it to my playlist", "what's the one", "who is the artist of the Mona Lisa", "name a song", "which song",
])
def test_not_asking_about_the_song(said):
    assert not asked(said)


def rows(*r):
    return json.dumps([dict(zip(("title", "artist", "app", "status", "current"), x)) for x in r])


def test_the_one_that_is_playing_wins():
    out = rows(("A video", "Someone - Topic", "Chrome", "Paused", True), ("One Dance", "Drake", "Spotify.exe", "Playing", False))
    t = pick_track(out)
    assert (t.title, t.artist, t.app, t.playing) == ("One Dance", "Drake", "Spotify", True)
    assert say(t) == "That's One Dance by Drake."
    paused = pick_track(rows(("A video", "Someone - Topic", "Chrome", "Paused", True)))
    assert say(paused) == "Nothing right now. A video by Someone is paused."
    assert pick_track("") is None and pick_track("[]") is None and pick_track(rows(("", "", "x", "Playing", True))) is None
    assert "Nothing is playing" in say(None)


def test_spotify_window_title():
    assert spotify_title("Drake - One Dance").title == "One Dance"
    assert spotify_title("Spotify Premium") is None


def test_answered_without_a_model(world):
    brain, prompts = make_brain()
    brain.gaming = world.mode()
    world.song = Track("One Dance", "Drake")
    r = brain.instant("What song is this?")
    assert r.text == "That's One Dance by Drake." and not prompts
    assert brain.history[-1] == ("What song is this?", r.text)


def test_a_question_is_put_together_when_it_can_be_heard(world):
    brain, _ = make_brain()
    speaker, asked = Speaker(), []
    announce = jmain.announcer(brain, speaker)

    def final():
        asked.append(jmain._busy.locked())  # no request can come between it and the answer
        return "It's done. Shall I send it?" if len(asked) == 1 else None
    assert announce("It's done.", urgent=False, final=final) and speaker.said == ["It's done. Shall I send it?"] and asked == [True]
    assert brain.history[-1][1] == "It's done. Shall I send it?"
    assert announce("Another one waits.", urgent=False, final=final) is False and len(speaker.said) == 1 and len(brain.history) == 1
    brain.gaming = world.mode()
    brain.gaming.say = announce
    start(world, brain.gaming)
    assert announce("It's done.", urgent=False, final=final) is False and len(asked) == 2  # kept as news, with nothing to say yes to
