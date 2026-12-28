"""More of Spotify by voice: liking, adding to a playlist, the queue, shuffle, more like this."""
import json
from contextlib import nullcontext

import pytest

from jarvis.actions import dj, music, spotify_app
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, ActionRunner, Plan
from test_actions import FakePC

MINE = ["tst3", "tst2", "Gym Bangers", "Late night study", "Old Iconic"]


@pytest.mark.parametrize("said,meant", [
    ("like this song", ("like", "", "")), ("Hey Jarvis, like this song.", ("like", "", "")), ("save this song", ("like", "", "")),
    ("add this to my liked songs", ("like", "", "")), ("put this song in my favourites", ("like", "", "")),
    ("add this to tst3", ("add", "", "tst3")), ("add this song to TST3", ("add", "", "TST3")), ("Add this to test three.", ("add", "", "test three")),
    ("add this song to my gym playlist", ("add", "", "my gym playlist")), ("put this in the old iconic playlist", ("add", "", "the old iconic playlist")),
    ("add Not Like Us to tst3", ("add", "Not Like Us", "tst3")), ("add this song to Road Trip", ("add", "", "Road Trip")),
    ("queue Not Like Us", ("queue", "Not Like Us", "")), ("queue up Nights by Frank Ocean", ("queue", "Nights by Frank Ocean", "")),
    ("add Not Like Us to the queue", ("queue", "Not Like Us", "")), ("play Nights next", ("queue", "Nights", "")),
    ("play Nights after this song", ("queue", "Nights", "")),
    ("what song is next", ("next", "", "")), ("what's next in the queue?", ("next", "", "")), ("what's the next song?", ("next", "", "")),
    ("what's in my queue", ("next", "", "")), ("what's coming up on Spotify", ("next", "", "")),
    ("shuffle on", ("shuffle", "on", "")), ("turn shuffle off", ("shuffle", "off", "")), ("turn on shuffle", ("shuffle", "on", "")),
    ("shuffle this playlist", ("shuffle", "on", "")), ("stop shuffling", ("shuffle", "off", "")), ("shuffle", ("shuffle", "on", "")),
    ("play more like this", ("similar", "", "")), ("play something similar", ("similar", "", "")), ("play more songs like this one", ("similar", "", "")),
    ("start a radio from this song", ("similar", "", "")),
    ("play something for studying", ("mood", "studying", "")), ("play something for my homework", ("mood", "studying", "")),
    ("put on some music for the gym", ("mood", "the gym", "")), ("play something to study to", ("mood", "studying", "")),
    ("play something to fall asleep to", ("mood", "sleeping", "")), ("play some chill music", ("mood", "relaxing", "")),
])
def test_understands(said, meant):
    a = dj.asked(said, lambda: MINE)
    assert a and (a.target, a.text, a.to) == meant


@pytest.mark.parametrize("said", [
    "add this to my calendar", "add this to my notes", "add milk to my shopping list", "add this to the email", "add padel to my calendar",
    "I like this song", "do you like this song", "play the next song", "next song", "play some Drake", "play my gym playlist", "what's next",
    "what's my next lesson", "put this on the left", "put Chrome on the left", "add this to Physics", "put it on the speaker",
    "what's coming up", "play that next", "queue this", "save this file", "play something", "play something for my mum",
    "give me something to work on", "find me something for the party", "find something to work on",
    "add this to tst3 and then email Omar", "add sunscreen to the packing list", "what song is this", "save this layout as study"])
def test_leaves_the_rest_alone(said):
    assert dj.asked(said, lambda: MINE) is None


def test_whats_next_is_about_music_only_while_some_is_playing():
    assert dj.asked("what's next?", lambda: MINE, lambda: True).target == "next"
    assert dj.asked("what's my next lesson?", lambda: MINE, lambda: True) is None


def test_picks_their_own_playlist_for_an_occasion():
    assert dj.for_occasion("studying", MINE) == "Late night study"
    assert dj.for_occasion("the gym", MINE) == "Gym Bangers"
    assert dj.for_occasion("a party", MINE) is None


class PC(FakePC):
    def spotify_playlists(self):
        return MINE

    def spotify_playing(self):
        return True

    def spotify(self, what, text="", to=""):
        self.calls.append((what, text, to))
        return "Done that."

    def play_music(self, what, hint=False):
        self.calls.append(("play", what))
        return f"Playing {what}."


@pytest.mark.parametrize("said,does", [
    ("add this to tst3", ("add", "", "tst3")), ("What's next?", ("next", "", "")), ("Oh, could you queue Not Like Us please?", ("queue", "Not Like Us", "")),
    ("play something for studying", ("play", "Late night study playlist")), ("play something for a party", ("play", "party mix")),
    ("play the next song", None), ("play tst3 playlist", ("play", "tst3 playlist"))])
def test_does_it_at_once(said, does):
    pc = PC()
    ActionRunner(pc, None).quick(said)
    assert [c for c in pc.calls if c[0] in (*dj.WHAT, "play")] == ([does] if does else [])


def test_a_model_can_ask_for_it_too():
    pc = PC()
    assert ActionRunner(pc, None).run(Plan(actions=[Action("spotify", "queue", text="Nights")])) == "Done that."
    assert "can't do dance" in ActionRunner(pc, None).run(Plan(actions=[Action("spotify", "dance")]))


# ---------- the Spotify app ----------
class App(PC):
    """Answers the scripts as the app did, with made-up songs."""
    def __init__(self, *answers):
        super().__init__()
        self.answers, self.scripts = list(answers), []

    def _powershell(self, script, timeout=15):
        self.scripts.append(script)
        return json.dumps(self.answers.pop(0)) if self.answers else ""

    def _start(self, what):
        self.calls.append(("start", what))


@pytest.fixture(autouse=True)
def no_window(monkeypatch):
    for name, value in {"_window": lambda pc: 7, "_windows": lambda: [(7, "Spotify Premium")], "_in_front": lambda: 7, "_minimised": lambda w: False,
                        "_bring_forward": lambda pc: pc.calls.append(("forward",)), "_own_playlist": lambda pc, what: "tst3"}.items():
        monkeypatch.setattr(spotify_app, name, value)
    monkeypatch.setattr(spotify_app.time, "sleep", lambda s: None)
    monkeypatch.setattr(spotify_app, "out_of_the_way", nullcontext)


ROWS = {"rows": ["More options for Not Like Us (Live) by Someone Else", "More options for Not Like Us by Kendrick Lamar", "More options for Like That by Future, Metro Boomin"]}


@pytest.mark.parametrize("answers,what,says", [
    ([{"did": "added", "on": "Nights by Frank Ocean"}], ("like",), "Added Nights by Frank Ocean to your Liked Songs."),
    ([{"did": "already", "on": "Nights by Frank Ocean"}], ("like",), "Nights by Frank Ocean is already in your Liked Songs."),
    ([{"did": "added", "on": "Like That by Future, Metro Boomin"}], ("add", "", "tst3"), "Added Like That by Future and Metro Boomin to tst3."),
    ([{"did": "already", "on": "Nights by Frank Ocean"}], ("add", "", "tst3"), "Nights by Frank Ocean is already in tst3."),
    ([ROWS, {"did": "added", "on": "Not Like Us by Kendrick Lamar"}], ("queue", "Not Like Us"), "Queued Not Like Us by Kendrick Lamar."),
    ([{"was": False, "now": True}], ("shuffle", "on"), "Shuffle is on."), ([{"was": False, "now": False}], ("shuffle", "off"), "Shuffle is already off."),
    ([{"rows": [{"song": "Stand by Me", "play": "Play Stand by Me by Ben E. King"}, {"song": "Nights", "play": "Play Nights by Frank Ocean"}]}], ("next",),
     "Next is Stand by Me by Ben E. King. Then Nights by Frank Ocean."),
    ([{"on": "x", "rows": []}], ("next",), "There's nothing next in Spotify."),
])
def test_works_the_app(answers, what, says):
    assert spotify_app.do(App(*answers), *what) == says


@pytest.mark.parametrize("answers,what,says", [
    ([{"error": "nothing on"}], ("like",), "no song on"), ([{"did": "unsure", "on": "Nights by Frank Ocean"}], ("like",), "didn't show"),
    ([{"error": "not theirs", "on": "Nights by Frank Ocean"}], ("add", "", "tst3"), "won't let me"), ([{"rows": []}], ("queue", "asdf"), "can't find"),
    ([ROWS], ("add", "Bohemian Rhapsody", "tst3"), "haven't added anything"), ([], ("next",), "isn't showing me its controls"),
])
def test_says_so_when_it_did_not_work(answers, what, says):
    with pytest.raises(ActionError, match=says):
        spotify_app.do(App(*answers), *what)


@pytest.mark.parametrize("prefs, says", [('autologin.username="sam"\nlanguage="ar"\n', "isn't in English"), ('language="en"\n', "looks signed out"),
                                         ('autologin.username="sam"\nlanguage="en"\n', "isn't showing me its controls")])
def test_what_is_behind_it_is_said_where_spotify_shows_it(tmp_path, monkeypatch, prefs, says):
    from jarvis.welcome import places

    (tmp_path / "prefs").write_text(prefs)
    monkeypatch.setattr(places, "MAC", False)
    monkeypatch.setattr(places.Spotify, "prefs", (str(tmp_path / "prefs"),))
    with pytest.raises(ActionError, match=says):
        spotify_app.do(App(), "next")


def test_a_question_of_his_stays_a_question(monkeypatch):
    from jarvis.actions import music

    monkeypatch.setattr(music, "trouble", lambda: music.NOT_ENGLISH)
    for said, stays in (("Which playlist: A or B?", True), ("I can't find Fred on Spotify.", True), ("Spotify isn't showing me its controls just now. Try again in a minute.", False)):
        with pytest.raises(ActionError) as e, music.explained():
            raise ActionError(said)
        assert (str(e.value) == said) is stays


def test_picks_the_song_that_was_named():
    assert "Kendrick" in spotify_app.pick("Not Like Us", ROWS["rows"])
    assert "Someone" in spotify_app.pick("Not Like Us by Someone Else", ROWS["rows"])
    assert spotify_app._find(App(ROWS), "Like That by Future", sure=True).endswith("Metro Boomin")


def test_a_name_with_a_quote_stays_text():
    pc = App(ROWS, {"did": "added", "on": "x"})
    spotify_app.do(pc, "queue", "Don't Stop'; exit")
    assert "'Dont" not in pc.scripts[0] and "Don''t Stop''; exit" in pc.scripts[0]


def test_what_was_in_front_is_put_back(monkeypatch):
    seen, front = [], iter([99, 7])
    monkeypatch.setattr(spotify_app, "out_of_the_way", music.out_of_the_way)
    monkeypatch.setattr(music, "_windows", lambda: [(7, "Spotify Premium")])
    monkeypatch.setattr(music, "_minimised", lambda w: False)
    monkeypatch.setattr(music, "_in_front", lambda: next(front))
    monkeypatch.setattr(music, "_to_front", seen.append)
    spotify_app.do(App({"was": False, "now": True}), "shuffle", "on")
    assert seen == [99]


@pytest.mark.parametrize("prefix,play,by", [
    ("Más opciones para", "Reproducir", "de"), ("Plus d’options pour", "Lire", "par"),
    ("Weitere Optionen für", "Abspielen", "von"), ("Altre opzioni per", "Riproduci", "di"),
    ("Mais opções para", "Tocar", "de"), ("المزيد من الخيارات لـ", "تشغيل", "بواسطة"),
])
def test_localised_track_names_keep_the_exact_button(prefix, play, by):
    row = f"{prefix} Blue Sky {by} Mira"
    assert spotify_app._find(App({"rows": [row]}), "Blue Sky by Mira", sure=True) == row
    assert spotify_app._song({"song": "Blue Sky", "play": f"{play} Blue Sky {by} Mira"}) == "Blue Sky by Mira"


def test_spotify_uses_control_ids_and_the_tracks_address_before_labels():
    pc = App({"was": False, "now": True}, {"rows": []}, {"rows": []})
    spotify_app.do(pc, "shuffle", "on")
    spotify_app.do(pc, "next")
    spotify_app._run(pc, spotify_app._RESULTS, query="Blue Sky")
    shuffle, queue, search = pc.scripts
    assert "AutomationId" in shuffle and "control-button-shuffle" in shuffle
    assert "queue-panel" in queue and "Warteschlange" in queue
    assert "/tracks" in search and ".Name -eq 'Songs'" not in search
    assert "Substring(13)" not in shuffle


def test_the_playlist_picker_and_radio_use_the_same_labels():
    from jarvis.actions import playlists

    assert playlists.names_in(["Blue Lista de reproducción • Mira", "Sky قائمة تشغيل • Mira", "Green Album • Mira"]) == ["Blue", "Sky"]
    pc = App("pressed")
    music._press_play(pc, 7, "", "Sky", "Mira - Blue", wait=0)
    assert "Reproducir" in pc.scripts[0] and "Más opciones" in pc.scripts[0]
