"""Making a game run smoother (game_tuner.py): what he changes, what he never touches, and putting it back."""
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import io

import pytest

from jarvis import game_frames as gf
from jarvis import game_settings as gs
from jarvis import game_tuner as gt
from jarvis import games
from jarvis.actions.pc import ActionError
from jarvis.game_frames import Look

INI = """;METADATA=(Diff=true)
[ScalabilityGroups]
sg.ResolutionQuality=100.000000
sg.ViewDistanceQuality=3
sg.ShadowQuality=3
sg.GlobalIlluminationQuality=3
sg.TextureQuality=3
sg.EffectsQuality=1

[/Script/Some.GameUserSettings]
bUseVSync=False
FrameRateLimit=0.000000
Name=José
ReflectionQuality=3
""".replace("\n", "\r\n")
HEAD = "Application,ProcessID,SwapChainAddress,PresentRuntime,SyncInterval,PresentFlags,AllowsTearing,PresentMode,TimeInSeconds,MsBetweenSimulationStart,MsBetweenPresents,MsGPUBusy"
SLOW = Look(45, 30, .97)


def table(times, pid=7, chain="0x1", busy=.9):
    return "".join(f"game.exe,{pid},{chain},DXGI,0,0,1,Hardware: Independent Flip,1.0,NA,{t},{t * busy}\r\n" for t in times)


class Windows:
    def __init__(self):
        self.kept = {("game_mode", ""): 1, ("power", ""): gs.BALANCED}
        self.at, self.best, self.names = 165, 165, ["NVIDIA GeForce RTX 4070"]

    def monitor(self):
        return "D1", self.at, self.best

    def cards(self):
        return self.names

    def read(self, key, where):
        return self.at if key == "refresh" else self.kept.get((key, where))

    def set(self, key, where, value):
        if key == "refresh":
            self.at = value
        else:
            self.kept[key, where] = value


class World:
    """A PC with one Unreal game, open."""

    def __init__(self, tmp_path, monkeypatch):
        self.root = tmp_path / "steamapps" / "common" / "Cave Game"
        exe = self.root / "Cave" / "Binaries" / "Win64" / "Cave-Win64-Shipping.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
        monkeypatch.setattr(games, "guarded", lambda g: g in games.GUARDED)
        monkeypatch.setattr(gt, "LOOK_EVERY", .01)
        self.ini = tmp_path / "local" / "Cave" / "Saved" / "Config" / "Windows" / gs.FILE
        self.ini.parent.mkdir(parents=True)
        self.ini.write_bytes(INI.encode())
        self.front = True
        self.here, self.windows, self.open, self.may, self.look, self.pids = True, Windows(), True, True, SLOW, []
        self.the = gt.Game("Cave Game", 7, str(exe))
        self.said, self.yes, self.clock, self.deeds = [], None, datetime(2026, 12, 26, 15), []
        self.brain = SimpleNamespace(actions=self, stage=SimpleNamespace(put_up=lambda **k: self.cards.append(k)),
                                     deeds=SimpleNamespace(did=lambda what, how, tag: self.deeds.append(how), taken_back=lambda tag: self.deeds.clear()))
        self.cards, self.file = [], tmp_path / "ws" / ".jarvis_game_tuner.json"
        self.tuner = self.make()

    def make(self):
        t = gt.GameTuner(self.brain, self.file, pc=self, frames=self, now=lambda: self.clock)
        t.tell = lambda text, yes=None, no=None, instead="": (self.said.append(text), setattr(self, "yes", yes), setattr(self, "no", no))
        return t

    # his hands
    def _ask(self, question, run, about=""):
        self.yes, self.pending = run, SimpleNamespace(refused=None)
        return question

    # the PC
    def game(self):
        return self.the if self.open else None

    def in_front(self):
        return self.open and self.front

    def running(self, exe):
        assert exe
        return self.open

    def installed(self):
        return ["Cave Game", "Quiet Farm"]

    def card(self):
        return "GeForce RTX 4070", 12, False

    # the frames
    def allowed(self):
        return self.may

    def join(self):
        return True

    def measure(self, pid):
        self.pids.append(pid)
        return self.look

    def close(self):
        pass

    def say(self, text):
        """What he says to it, and once he has measured or changed something."""
        n = len(self.said)
        said = self.tuner.handle(text)
        if said and said.startswith("Keep playing"):
            self.until(lambda: len(self.said) > n)
            return self.said[-1]
        return said

    def until(self, done):
        import time

        end = time.time() + 5
        while not done():
            assert time.time() < end, self.said
            time.sleep(.005)


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    yield w
    w.tuner.close()


# ---------- reading the frames ----------
def test_frames_are_counted_for_the_right_picture():
    look = gf.read(HEAD + "\r\n" + table([10] * 198 + [50, 50]) + table([1] * 900, pid=8) + table([5] * 70, chain="0x2"), 7)
    assert round(look.fps) == 96 and round(look.low) == 20 and round(look.card, 2) == .9 and look.dips
    assert gf.read(HEAD + "\r\n" + table([10] * 20), 7) is None and gf.read("", 7) is None
    assert gf.read(HEAD + "\r\n" + table([10] * 99).replace(",9.0\r", ",NA\r"), 7).card is None


def test_only_intels_own_program_is_run(tmp_path, monkeypatch):
    class Reply(io.BytesIO):
        geturl = lambda self: gf.URL
    f = gf.Frames(tmp_path)
    monkeypatch.setattr(gf.urllib.request, "build_opener", lambda *a: SimpleNamespace(open=lambda url, timeout: Reply(b"something else")))
    monkeypatch.setattr(gf.subprocess, "Popen", lambda *a, **k: pytest.fail("it ran"))
    (tmp_path / gf.NAME).write_bytes(b"x" * gf.SIZE)
    with pytest.raises(ActionError, match="as Intel published it"):
        f.measure(7)


def test_what_windows_is_asked_can_hold_no_other_command():
    assert gf.join_words("Performance Log Users", r"PC\Mo") == r'localgroup "Performance Log Users" "PC\Mo" /add'
    for bad in ('Mo" & calc "', "", "a\nb"):
        with pytest.raises(ActionError):
            gf.join_words("Performance Log Users", bad)


# ---------- choosing ----------
def changes(world, look, screen=165, **k):
    return {c["key"].split("|")[1]: c["now"] for c in gs.plan_file(world.ini, look, screen, **k)}


def test_what_is_changed_goes_by_what_holds_it_back(world):
    much = changes(world, SLOW)
    assert much == {"sg.ShadowQuality": "1", "sg.GlobalIlluminationQuality": "1", "ReflectionQuality": "2"}
    assert changes(world, Look(30, 20, .97))["sg.ResolutionQuality"] == "80.000000"
    assert changes(world, Look(90, 70, .97)) == {"sg.ShadowQuality": "2", "sg.GlobalIlluminationQuality": "2", "ReflectionQuality": "2"}
    assert changes(world, Look(90, 50, .5)) == {"sg.ViewDistanceQuality": "2", "sg.ShadowQuality": "2"}   # the processor
    assert changes(world, Look(164, 150, .9)) == {}                                                        # as smooth as it gets
    assert "sg.TextureQuality" in changes(world, SLOW, card_full=True)
    world.ini.write_bytes(INI.replace("FrameRateLimit=0.000000", "FrameRateLimit=60.000000").encode())
    assert changes(world, Look(60, 58, .4)) == {"FrameRateLimit": "165.000000"}                            # only a limit
    world.ini.write_bytes(INI.encode())
    assert changes(world, Look(100, 95, .5)) == {} and gs.held(Look(100, 95, .5), 165) == 100                 # one he can't see


def test_the_file_keeps_everything_else(world):
    before = world.ini.read_bytes()
    at = "ScalabilityGroups|sg.ShadowQuality"
    assert gs.write(world.ini, [(at, "3", "1"), ("ScalabilityGroups|sg.EffectsQuality", "3", "1")]) == [at]
    assert world.ini.read_bytes() == before.replace(b"sg.ShadowQuality=3", b"sg.ShadowQuality=1")
    gs.write(world.ini, [(at, "1", "3")])
    assert world.ini.read_bytes() == before
    world.ini.write_bytes(INI.encode("utf-16"))
    gs.write(world.ini, [(at, "3", "2")])
    assert world.ini.read_bytes() == INI.replace("ShadowQuality=3", "ShadowQuality=2").encode("utf-16")
    world.ini.chmod(0o444)
    with pytest.raises(ActionError, match="locked"):
        gs.write(world.ini, [(at, "2", "1")])


def test_what_windows_holds_back():
    pc = Windows()
    game = r"D:\Games\Cave.exe"
    assert gs.plan_windows(pc, game) == []
    pc.at, pc.names = 60, ["Intel(R) UHD Graphics", "NVIDIA GeForce RTX 4060 Laptop GPU"]
    pc.kept = {("game_mode", ""): 0, ("power", ""): gs.SAVER, ("card", game): "SwapEffectUpgradeEnable=1;GpuPreference=1;"}
    assert {c["key"]: c["now"] for c in gs.plan_windows(pc, game)} == {"refresh": 165, "game_mode": 1, "power": gs.BALANCED, "card": "GpuPreference=2;SwapEffectUpgradeEnable=1;"}


# ---------- the whole way ----------
def test_measure_change_measure_again_and_put_back(world):
    before = world.ini.read_bytes()
    world.windows.at = 60
    said = world.say("Can you make this game run smoother?")
    assert said.startswith("Cave Game runs at 45 frames a second, and about 30 at its slowest") and said.endswith("Shall I?") and world.pids == [7]
    said = world.yes()
    assert "When you close Cave Game I'll change its settings" in said and world.windows.at == 165 and world.ini.read_bytes() == before
    assert "wait until you close it" in world.say("what's my frame rate")
    world.open = False
    world.until(lambda: "are changed" in world.said[-1])
    assert b"sg.ShadowQuality=1" in world.ini.read_bytes()
    world.open, world.look = True, Look(72, 55, .9)
    assert world.say("measure it again").startswith("Cave Game went from 45 to 72 frames a second, and its slowest moments from 30 to 55")
    assert "| Frames a second | 45 | 72 |" in world.cards[-1]["text"]
    assert "I'll put Cave Game's settings back when you close it" in world.say("put my game settings back")
    assert world.windows.at == 60 and not world.deeds
    world.open = False
    world.until(lambda: "back as they were" in world.said[-1])
    assert world.ini.read_bytes() == before
    with pytest.raises(ActionError):
        world.tuner.put_back(world.tuner.kept["games"][-1]["id"])


def test_changes_wait_through_a_restart_of_his(world):
    world.say("make this game run smoother")
    world.yes()
    world.tuner.close()
    world.tuner = world.make()
    world.tuner.watch()
    world.open = False
    world.until(lambda: "are changed" in world.said[-1])
    assert b"sg.ShadowQuality=1" in world.ini.read_bytes()


def test_undone_before_the_game_was_closed(world):
    before = world.ini.read_bytes()
    world.say("make this game run smoother")
    world.yes()
    world.tuner.put_back(world.deeds[-1]["id"])
    world.open = False
    world.until(lambda: not world.tuner._watching)
    assert world.ini.read_bytes() == before


def test_what_the_user_changed_since_stays(world):
    world.open, world.tuner.plan = False, None
    world.tuner._offer(world.the, SLOW)
    world.yes()
    world.until(lambda: "are changed" in (world.said or [""])[-1])
    world.ini.write_bytes(world.ini.read_bytes().replace(b"sg.ShadowQuality=1", b"sg.ShadowQuality=0"))
    assert "What has been changed since, I left" in world.say("put my game settings back")
    assert b"sg.ShadowQuality=0" in world.ini.read_bytes() and b"\nReflectionQuality=3" in world.ini.read_bytes()


def test_no_difference_is_said(world):
    world.say("make this game run smoother")
    world.yes()
    world.open = False
    world.until(lambda: "are changed" in world.said[-1])
    world.open = True
    assert "made no real difference" in world.say("did that help")
    world.ini.write_bytes(INI.encode())  # the game wrote its own again
    assert "The game put 3 of my changes back itself" in world.say("measure it again")


# ---------- an anti-cheat ----------
@pytest.mark.parametrize("how", ["named", "beside", "hidden"])
def test_a_guarded_game_is_neither_measured_nor_touched(world, how):
    if how == "beside":
        (world.root / "EasyAntiCheat").mkdir()
    world.the = gt.Game("Fortnite" if how == "named" else "Cave Game", 7, "" if how == "hidden" else world.the.path)
    before = world.ini.read_bytes()
    world.windows.at = 60
    said = world.say("make this game run smoother")
    assert "a ban can't be undone" in said and world.pids == []
    world.yes()
    assert world.windows.at == 165 and not world.tuner._waiting() and world.ini.read_bytes() == before
    said = world.say("measure it anyway")
    assert world.pids == [7] and "45 frames a second" in said and not any(c["in"] == "file" for c in (world.tuner.plan or {"changes": []})["changes"])


# ---------- Windows' permission ----------
def test_windows_has_to_allow_it_first(world):
    world.may = False
    assert "Shall I have Windows ask you?" in world.say("make this game run smoother") and not world.pids
    assert "sign out and in again" in world.yes()
    assert "from the next time you sign in" in world.say("make this game run smoother")
    assert "Shall I?" in world.say("without measuring") and world.tuner.plan["look"] is None
    world.clock += timedelta(days=8)
    assert "Shall I have Windows ask you?" in world.say("make this game run smoother")


# ---------- what is about this ----------
def test_what_he_takes_for_this(world):
    for text in ("make Cave Game run smoother", "optimise my game settings", "get me more fps", "boost my fps in cave game", "fix the stuttering in this game", "make it run faster"):
        assert world.say(text) and world.tuner.plan, text
        world.tuner.plan = None
    for text in ("make my PC run faster", "optimise my essay", "make Chrome run faster", "tune my guitar", "put my settings back", "did that help", "tune it up a notch", "without measuring it",
                 "change my game", "fix the lag"):
        world.tuner.asked_for = None
        assert world.say(text) is None, text
    assert world.say("make Quiet Farm run smoother").startswith("Start Quiet Farm")
    world.open = False
    assert "don't see a game" in world.say("make my game run smoother") and world.say("make it run faster") is None
    world.here = False
    assert "only tune games on a Windows PC" in world.say("make this game run smoother") and world.say("make it run faster") is None


def test_an_old_plan_is_not_agreed_to_late(world):
    world.say("make this game run smoother")
    yes, world.clock = world.yes, world.clock + timedelta(hours=1)
    assert "runs at 45" in world.say("tune it") and not world.tuner.kept["games"]  # he measures afresh
    assert "already" in yes() and "When you close" in world.yes()


def test_a_no_ends_the_plan(world):
    world.say("make this game run smoother")
    world.no()
    assert world.tuner.plan is None and world.say("tune it") and world.pids == [7, 7]   # measured again, nothing changed
    assert world.say("make those changes") is None


def test_two_rounds_go_back_together(world):
    before = world.ini.read_bytes()
    for ask in ("make this game run smoother", "even smoother"):
        world.open = True
        world.say(ask)
        world.yes()
        world.open, n = False, len(world.said)
        world.until(lambda: len(world.said) > n and not world.tuner._watching)
    assert b"\nReflectionQuality=1" in world.ini.read_bytes()
    world.open, n = True, len(world.said)
    assert "when you close it" in world.say("put my game settings back")
    world.open = False
    world.until(lambda: not world.tuner._waiting() and not world.tuner._watching)
    assert world.ini.read_bytes() == before


def test_a_game_behind_other_windows_takes_no_other_requests(world):
    world.say("make this game run smoother")
    world.yes()
    world.front = False
    for text in ("make it run faster", "optimise this", "did that help", "is it better", "check it", "test it", "even faster"):
        assert world.say(text) is None, text


def test_another_question_keeps_its_yes(monkeypatch):
    from jarvis import main

    said, asked = [], []
    hands = SimpleNamespace(awaiting=lambda: waiting[0], _ask=lambda q, run, about: asked.append(q), pending=SimpleNamespace(refused=None))
    waiting, tuner = [True], SimpleNamespace(watch=lambda: None)
    main._tune_games(SimpleNamespace(game_tuner=tuner, actions=hands, quizzing=lambda: False), SimpleNamespace(last_interrupted=False), lambda text, **k: said.append(text) or True)
    tuner.tell("Shall I?", lambda: "", None, "Say tune it.")
    assert said == ["Say tune it."] and not asked
    waiting[0] = False
    tuner.tell("Shall I?", lambda: "", None, "Say tune it.")
    assert said[1:] == asked == ["Shall I?"]
    main._offered.clear()
