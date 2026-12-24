"""Opening GTA with the user's Spotify, and Spotify's own volume."""
import pytest

from jarvis.actions import gta, spotify_volume
from jarvis.actions.gta import Gta, asked
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, ActionRunner, Plan
from jarvis.brain import Brain
from jarvis.config import load_config
from test_actions import FakePC


@pytest.mark.parametrize("said,meant", [
    ("open GTA VI", ("6", "")), ("Open GTA 6", ("6", "")), ("launch Grand Theft Auto six", ("6", "")), ("play G.T.A. 6", ("6", "")),
    ("let's play GTA VI", ("6", "")), ("start up GTA six", ("6", "")), ("open G T A 6", ("6", "")), ("open GTA-6", ("6", "")), ("open GTA6", ("6", "")),
    ("open GTA VI with my Spotify", ("6", "spotify")), ("open GTA 6 and play my Spotify on the radio on max volume", ("6", "spotify")),
    ("open GTA 6 and put Spotify on the radio at full volume, playing a song from the TST3 playlist", ("6", "tst3")),
    ("open GTA 6 and play my gym playlist", ("6", "gym")), ("open GTA 6 with tst3 on the radio", ("6", "tst3")),
    ("play GTA 6 with my Spotify playlist", ("6", "spotify")), ("open GTA 6 without music", ("6", "none")), ("open GTA 6 with no music", ("6", "none")),
    ("open GTA V", ("5", "")), ("open GTA 5 with my Spotify", ("5", "spotify")), ("open GTA", ("", "")), ("open GTA with my Spotify", ("", "spotify")),
    ("put my Spotify on the GTA radio", ("radio", "spotify")), ("turn on the GTA radio", ("radio", "spotify")), ("play tst3 on the GTA radio", ("radio", "tst3")),
])
def test_understands(said, meant):
    a = asked(said)
    assert a and (a.tool, a.target, a.text) == ("gta", *meant)


@pytest.mark.parametrize("said", [
    "open GTA 6 and Discord", "open GTA 6 then email Omar", "when does GTA 6 come out on PC", "play the GTA 6 trailer", "play the GTA 6 soundtrack",
    "close GTA 6", "open Spotify", "play some Drake", "turn on the radio", "play the radio", "open GTA 6 and set a timer for an hour",
    "remind me to play GTA 6 tonight", "open GTA 6 wiki", "open GTA San Andreas"])
def test_leaves_the_rest_alone(said):
    assert asked(said) is None


class PC(FakePC):
    def __init__(self, apps=(), fails=""):
        super().__init__()
        self.names, self.fails = list(apps), fails

    def apps(self):
        return [{"Name": n, "AppID": n} for n in self.names]

    def resolve(self, what):
        return ("app", what, what) if what in self.names else None

    def open(self, what):
        self.calls.append(("open", what)); return what

    def spotify_volume(self, how, amount):
        self.calls.append(("spotify_volume", how, amount)); return amount

    def play_music(self, what, hint=False):
        self.calls.append(("play", what))
        if self.fails:
            raise ActionError(self.fails)
        return "Playing tst3, starting with Nights by Frank Ocean."


@pytest.fixture(autouse=True)
def no_shortcuts(monkeypatch):
    monkeypatch.setattr(gta, "_shortcuts", lambda: [])


def hands(pc, **k):
    r = ActionRunner(pc, None, settle_seconds=0)
    r.gta = Gta(**{"playlist": "tst3", **k})
    return r


def test_on_a_console_the_music_still_plays_and_he_says_why_the_game_did_not_open():
    pc = PC()
    said = hands(pc).quick("Hey Jarvis, open GTA VI with my Spotify please")
    assert pc.calls == [("play", "tst3 playlist"), ("spotify_volume", "set", 100)]
    assert "isn't on this PC" in said and "console" in said and "Nights by Frank Ocean" in said and "full volume" in said
    assert "Opening" not in said


def test_the_radio_tip_is_said_once():
    r = hands(PC())
    assert "radio off" in r.quick("open GTA 6") and "radio off" not in r.quick("open GTA 6")


def test_opens_the_game_last_so_it_ends_up_in_front():
    pc = PC(["Grand Theft Auto VI", "Rockstar Games Launcher"])
    said = hands(pc).quick("open GTA 6")
    assert pc.calls == [("play", "tst3 playlist"), ("spotify_volume", "set", 100), ("open", "Grand Theft Auto VI")]
    assert said.startswith("Opening GTA VI.")


def test_a_console_is_reached_through_remote_play_if_that_is_installed():
    pc = PC(["PS Remote Play"])
    said = hands(pc).quick("open GTA 6")
    assert pc.calls[-1] == ("open", "PS Remote Play") and "PS Remote Play" in said


def test_a_way_in_can_be_set():
    pc = PC(["Moonlight", "Grand Theft Auto VI"])
    hands(pc, open_with="Moonlight").quick("open GTA 6")
    assert pc.calls[-1] == ("open", "Moonlight")
    pc = PC()
    hands(pc, open_with="steam://rungameid/1").quick("open GTA 6")
    assert pc.calls[-1] == ("_start", "steam://rungameid/1")


def test_gta_five_comes_from_its_desktop_shortcut_and_is_never_opened_for_six(monkeypatch):
    monkeypatch.setattr(gta, "_shortcuts", lambda: [r"C:\Users\x\Desktop\Grand Theft Auto V Enhanced.url"])
    pc = PC()
    assert hands(pc).quick("open GTA 5") == "Opening GTA V."
    assert pc.calls == [("_start", r"C:\Users\x\Desktop\Grand Theft Auto V Enhanced.url")]
    pc = PC()
    hands(pc).quick("open GTA 6")
    assert not [c for c in pc.calls if c[0] in ("_start", "open")]
    pc = PC()
    assert hands(pc).quick("open GTA").startswith("Opening GTA V.")  # just "GTA": the one that is here


@pytest.mark.parametrize("name,number", [("Grand Theft Auto V Enhanced", "5"), ("Grand Theft Auto VI", "6"), ("GTA 6", "6"), ("GTA V", "5"),
                                         ("GTA 6 Mod Manager", None), ("Grand Theft Auto IV", None), ("Uninstall GTA V", None)])
def test_which_game_a_shortcut_is(name, number):
    assert gta.which(name) == number


def test_five_missing_is_an_error():
    pc = PC()
    assert "can't find GTA V" in hands(pc).quick("open GTA 5 with my Spotify") and not pc.calls


def test_music_that_fails_does_not_stop_the_game():
    pc = PC(["Grand Theft Auto VI"], fails="I can't find a playlist called tst3 in your Spotify library.")
    said = hands(pc).quick("open GTA 6")
    assert pc.calls[-1] == ("open", "Grand Theft Auto VI") and "can't find a playlist called tst3" in said
    assert "volume" not in said and ("spotify_volume", "set", 100) not in pc.calls


def test_a_game_that_fails_says_so_and_what_is_playing():
    pc = PC(["Grand Theft Auto VI"])
    pc.open = lambda what: (_ for _ in ()).throw(ActionError("Windows wouldn't open that."))
    said = hands(pc).quick("open GTA 6")
    assert "wouldn't open that" in said and "Opening" not in said and "Nights" in said


def test_without_music():
    pc = PC(["Grand Theft Auto VI"])
    assert hands(pc).quick("open GTA 6 without music") == "Opening GTA VI." and pc.calls == [("open", "Grand Theft Auto VI")]
    pc = PC(["Grand Theft Auto VI"])
    hands(pc, music=False).quick("open GTA 6")
    assert pc.calls == [("open", "Grand Theft Auto VI")]
    hands(pc, music=False).quick("open GTA 6 with my Spotify")
    assert ("play", "tst3 playlist") in pc.calls


def test_with_no_playlist_set_spotify_carries_on():
    pc = PC()
    said = hands(pc, playlist="").quick("open GTA 6")
    assert pc.calls == [("spotify_resume",), ("spotify_volume", "set", 100)] and "full volume" in said


def test_just_the_radio():
    pc = PC(["Grand Theft Auto VI"])
    said = hands(pc).quick("put my Spotify on the GTA radio")
    assert not [c for c in pc.calls if c[0] == "open"] and ("play", "tst3 playlist") in pc.calls and "isn't on this PC" not in said


class Sound:
    def __init__(self): self.moved = 0
    def for_music(self): self.moved += 1; return "It's on the JBL."
    def knows(self, where): return False


def test_music_goes_to_the_speaker_for_a_console_but_not_with_a_game_on_the_pc():
    r = hands(PC()); r.sound = Sound()
    assert "It's on the JBL." in r.quick("open GTA 6") and r.sound.moved == 1
    r = hands(PC(["Grand Theft Auto VI"])); r.sound = Sound()
    r.quick("open GTA 6")
    assert r.sound.moved == 0  # the game's own sound would go too


def test_a_plan_from_the_model_reports_what_really_happened():
    said = hands(PC()).run(Plan(say="Opening GTA VI.", actions=[Action("gta", "6")]))
    assert "Opening" not in said and "isn't on this PC" in said


def test_switched_off():
    r = ActionRunner(PC(), None, settle_seconds=0)
    assert r.quick("open GTA 6") is None
    assert "switched off" in r.run(Plan(actions=[Action("gta", "6")]))


def test_through_the_brain_with_no_model():
    pc = PC()
    b = Brain(load_config(), ask=lambda *a, **k: pytest.fail("asked a model"), actions=hands(pc))
    for said in ("Hey Jarvis, open GTA 6.", "Jarvis, could you open GTA VI with my Spotify on max volume?"):
        assert "Nights" in b.instant(said).text


def test_from_the_config():
    cfg = load_config()
    g = gta.make_gta(cfg)
    assert g and g.playlist == "" and g.volume == 100 and g.music
    cfg.raw["gta"] = {"enabled": False}
    assert gta.make_gta(cfg) is None
    cfg.raw["gta"] = {"playlist": "tst3", "spotify_volume": 70}
    assert (gta.make_gta(cfg).playlist, gta.make_gta(cfg).volume) == ("tst3", 70)


# ---------- Spotify's own volume ----------
@pytest.mark.parametrize("said,how,count", [
    ("Spotify to max volume", "set", 100), ("put Spotify on full volume", "set", 100), ("set Spotify's volume to 50", "set", 50),
    ("set the Spotify volume to fifty percent", "set", 50), ("turn Spotify up", "up", 10), ("turn Spotify down a lot", "down", 30),
    ("turn the volume down on Spotify", "down", 10), ("max volume on Spotify", "set", 100), ("Spotify volume 30", "set", 30),
    ("turn Spotify up to max", "set", 100)])
def test_understands_spotifys_volume(said, how, count):
    a = spotify_volume.asked(said)
    assert (a.tool, a.target, a.text, a.count) == ("volume", how, "spotify", count)


@pytest.mark.parametrize("said", ["volume up", "set the volume to 50", "open Spotify", "turn it up", "turn Spotify on", "bring Spotify up", "play Drake on Spotify"])
def test_other_volume_requests_are_the_pcs(said):
    assert spotify_volume.asked(said) is None


def test_spotifys_volume_leaves_the_pcs_alone():
    pc = PC()
    r = ActionRunner(pc, None, settle_seconds=0)
    assert r.quick("Spotify to full volume") == "Spotify's volume is at 100 percent."
    assert pc.calls == [("spotify_volume", "set", 100)]


class Shell:
    def __init__(self, *answers): self.answers, self.scripts = list(answers), []
    def _powershell(self, script, timeout=15): self.scripts.append(script); return self.answers.pop(0)


def test_moves_the_slider(monkeypatch):
    monkeypatch.setattr(spotify_volume, "IS_WINDOWS", True)
    monkeypatch.setattr(spotify_volume, "_window", lambda pc: 7)
    pc = Shell("100\n")
    # Without [double], PowerShell takes the whole-number Min and Max, and 60 percent becomes 100.
    assert spotify_volume.change(pc, "set", 100) == 100 and "[Math]::Min([double]1, [double](1.0))" in pc.scripts[0] and "[IntPtr]7" in pc.scripts[0] and "Change volume" in pc.scripts[0]


def test_uses_spotifys_own_keys_when_its_slider_is_out_of_reach(monkeypatch):
    front, pressed = [7], []
    monkeypatch.setattr(spotify_volume, "IS_WINDOWS", True)
    monkeypatch.setattr(spotify_volume, "_window", lambda pc: 7)
    monkeypatch.setattr(spotify_volume, "_bring_forward", lambda pc: None)
    monkeypatch.setattr(spotify_volume, "_in_front", lambda: front[0])
    monkeypatch.setattr(spotify_volume.time, "sleep", lambda s: None)

    def change(how, amount):
        pc = Shell("")
        pc.press = pressed.append
        pressed.clear()
        return spotify_volume.change(pc, how, amount)
    assert change("set", 100) == 100 and len(pressed) >= 10 and set(pressed) == {"ctrl+up"}
    assert change("set", 30) == 30 and pressed.count("ctrl+down") >= 10 and pressed[-4:] == ["ctrl+down"] + 3 * ["ctrl+up"]
    assert change("down", 30) is None and pressed == 3 * ["ctrl+down"]
    front[0] = 9
    with pytest.raises(ActionError):
        change("set", 100)
    assert not pressed  # never into another app
