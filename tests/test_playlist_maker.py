"""Playlists made to order (playlist_maker.py). No Spotify and no Claude: both are played here, with made-up songs."""
import json

import pytest

from jarvis import playlist_maker as pm
from jarvis.actions.pc import ActionError
from jarvis.claude_backend import ClaudeError
from jarvis.playlist_maker import Gate, PlaylistMaker, understand, understand_change
from together import everything, owner

T = "mcp__claude_ai_Spotify__"
URI, OTHER = "spotify:playlist:" + "A" * 22, "spotify:playlist:" + "B" * 22


@pytest.mark.parametrize("said, what, long, name", [
    ("Make me an hour of calm study music", "calm study music", 60, ""), ("Hey Jarvis, make me an hour of calm study music.", "calm study music", 60, ""),
    ("make me a playlist for the gym", "for the gym", 0, ""), ("Make me a 30 minute gym playlist", "gym", 30, ""), ("create a two hour playlist of 90s hip hop", "of 90s hip hop", 120, ""),
    ("make me a playlist of Frank Ocean and SZA songs", "of Frank Ocean and SZA songs", 0, ""), ("can you put together a chill playlist", "chill", 0, ""),
    ("make me some study music", "study music", 0, ""), ("make a playlist for driving that's an hour and a half long", "for driving", 90, ""),
    ("make me a gym playlist called Leg Day", "gym", 0, "Leg Day"), ("make me a playlist called Road Trip", "Road Trip", 0, "Road Trip"),
    ("make me 45 minutes of lofi beats", "lofi beats", 45, ""), ("make me half an hour of jazz", "jazz", 30, ""), ("make me a playlist", "", 0, ""),
    ("make me a 2.5 hour jazz playlist", "jazz", 150, ""), ("make me 1.5 hours of calm music", "calm music", 90, ""), ("make me a 1:30 hour gym playlist", "gym", 90, "")])
def test_understands_a_new_one(said, what, long, name):
    a = understand(said)
    assert a and (a.tool, a.target, a.text.removeprefix("of ") , a.count, a.to) == ("make_playlist", "new", what.removeprefix("of "), long, name)


@pytest.mark.parametrize("said", [
    "make me a quiz on osmosis", "make the music louder", "play some calm music", "play my gym playlist", "add this song to my gym playlist", "make me a cup of tea", "make me a playlist on YouTube",
    "make a playlist with this song", "make me a presentation about jazz", "make an hour of study time in my calendar", "make me a study plan for an hour", "make me a playlist and then email Omar",
    "every morning make me a playlist", "how do I make a playlist?", "create a new version of my essay", "make me laugh", "make a list of songs I need to learn"])
def test_leaves_other_things_alone(said):
    assert understand(said) is None


@pytest.mark.parametrize("said, always", [
    ("less piano", True), ("Less piano please", True), ("no vocals", True), ("more guitar", True), ("a bit more upbeat", True), ("without lyrics", True), ("fewer slow songs", True), ("take the piano out of the playlist", True),
    ("make the playlist longer", True), ("make it longer", False), ("make it two hours", False), ("make it calmer", False), ("less Drake", False), ("add some Frank Ocean", False), ("take out the sad ones", False)])
def test_understands_a_change(said, always):
    assert understand_change(said, True) and bool(understand_change(said, False)) == always


@pytest.mark.parametrize("said", [
    "no thanks", "no problem", "more details", "less than ten", "make it louder", "make it stop", "make it 6 pm", "no", "next song", "add this song to my gym playlist", "add milk to my shopping list", "remove the alarm",
    "play the playlist", "what songs are on the playlist", "no more questions", "make it more formal", "make the email shorter", "shuffle the playlist", "no more music in the email"])
def test_not_a_change(said):
    assert understand_change(said, True) is None


# ---------- a pretend Spotify, worked by a pretend Claude ----------
def track(n: int, name: str, minutes: float = 4) -> dict:
    return {"uri": f"spotify:track:{n:022d}", "entity_type": "MUSIC", "name": name, "creators": [{"name": "Someone", "uri": "spotify:artist:x"}],
            "parent": {"uri": "spotify:album:x", "name": "Some album"}, "playback": {"duration_ms": str(int(minutes * 60_000))}}


SONGS = [track(n, f"Piano {n}" if n % 3 == 0 else f"Song {n}") for n in range(1, 19)]
u = lambda *n: [f"spotify:track:{x:022d}" for x in n]


class Spotify:
    """Does what it is told, if the gate lets it, and tells the gate as Claude Code would."""
    def __init__(self, *steps, servers=({"name": "claude.ai Spotify", "status": "connected"},), wait=0, premium=True, fails=None):
        self.steps, self.servers, self.wait, self.premium, self.fails = list(steps), list(servers), wait, premium, fails
        self.lists, self.library, self.refused, self.prompts, self.catalog = {OTHER: list(SONGS[:3])}, {OTHER}, [], [], {s["uri"]: s for s in SONGS + [track(n, f"Guitar {n}") for n in range(50, 60)]}

    def __call__(self, prompt, schema, may, see):
        self.prompts.append(prompt)
        see({"type": "system", "subtype": "init", "mcp_servers": self.servers})
        for i, (tool, args) in enumerate(self.steps.pop(0) if self.steps else []):
            see({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": str(i), "name": T + tool, "input": args}]}})
            no = may(T + tool, args)
            if no:
                self.refused.append((tool, no))
            said = no or json.dumps(self.do(tool, args))
            see({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": str(i), "is_error": bool(no), "content": said if i % 2 else [{"type": "text", "text": said}]}]}})
        if self.fails:
            raise self.fails
        return {"done": True}

    def do(self, tool, a):
        at = a.get("playlist_uri") or a.get("uri")
        if tool == "generate_playlist":
            if not self.premium:
                return {"error": {"code": "NOT_SUBSCRIBED"}}
            self.lists[URI] = list(SONGS)
            return {"entities": [{"uri": URI, "name": "Calm Study", "entity_type": "COLLECTION"}]}
        if tool == "get_collection_items":
            self.wait -= 1
            return {"entities": [], "status": "GENERATION_IN_PROGRESS"} if self.wait >= 0 else {"entities": self.lists[at], "status": "READY"}
        if tool == "query_catalog":
            return {"results": [{"entities": [self.catalog[x]]} for x in a["found"]]}
        if tool == "add_playlist_items":
            self.lists[at] += [self.catalog[x] for x in a["uris"]]
        if tool == "remove_playlist_items":
            self.lists[at] = [s for s in self.lists[at] if s["uri"] not in a["uris"]]
        if tool in ("save_to_library", "remove_from_library"):
            (self.library.add if tool[0] == "s" else self.library.discard)(at)
        return {"status": "OK"}


NEW = [("generate_playlist", {"prompt": "Create a playlist"}), ("get_collection_items", {"uri": URI}), ("remove_playlist_items", {"playlist_uri": URI, "uris": u(16, 17, 18)}), ("save_to_library", {"uri": URI})]
LESS = [("query_catalog", {"found": u(50, 51)}), ("add_playlist_items", {"playlist_uri": URI, "uris": u(50, 51)}), ("remove_playlist_items", {"playlist_uri": URI, "uris": u(3, 6, 9)})]


def maker(tmp_path, *steps, **kw):
    s = Spotify(*steps, **kw)
    m = PlaylistMaker(ask=s, path=tmp_path / "made.json")
    m.played = []
    m.play = lambda what: m.played.append(what) or "Playing Calm Study, starting with Song 1 by Someone."
    return m, s


def test_makes_it_starts_it_and_changes_it(tmp_path):
    m, s = maker(tmp_path, NEW, LESS)
    assert m.act("new", "calm study music", 60) == "Calm Study: 15 songs, an hour, starting with Song 1 by Someone."
    assert m.played == [f"Calm Study {URI}"] and URI in s.library and "60 minutes" in s.prompts[0]
    assert m.card["text"].startswith("15 songs, an hour\n\n1. Song 1 by Someone")
    m.last_said = lambda: "Calm Study: 15 songs, an hour, starting with Song 1 by Someone."
    assert m.asked("make it calmer") and m.asked("less piano")
    m.on_now = lambda: "Song 1"
    assert m.act("change", "less piano") == "I took out 3 songs and put in 2 songs. Calm Study is 14 songs now, 56 minutes."
    assert len(m.played) == 1 and not s.refused  # what is on isn't one of those, so it goes on
    assert [x["name"] for x in s.lists[URI]] == [x["title"] for x in m.last().songs]  # what he thinks is in it really is
    assert PlaylistMaker(path=tmp_path / "made.json").last().songs == m.last().songs


def test_starts_it_afresh_when_the_song_that_is_on_went(tmp_path):
    m, _ = maker(tmp_path, NEW, LESS)
    m.act("new", "calm study music")
    m.on_now = lambda: "Piano 3"
    m.act("change", "less piano")
    assert len(m.played) == 2


def test_undoing_both(tmp_path):
    back = [("add_playlist_items", {"playlist_uri": URI, "uris": u(3, 6, 9)}), ("remove_playlist_items", {"playlist_uri": URI, "uris": u(50, 51)})]
    m, s = maker(tmp_path, NEW, LESS, back, [("remove_from_library", {"uri": URI})])
    m.act("new", "calm study music")
    m.act("change", "less piano")
    m.put_back(URI, m.deed["was"], m.deed["now"])
    assert {x["uri"] for x in s.lists[URI]} == set(u(*range(1, 16)))
    m.forget(URI, "Calm Study")
    assert s.library == {OTHER} and m.last() is None and not s.refused


def test_nothing_else_in_their_spotify_can_be_touched(tmp_path):
    bad = [("remove_playlist_items", {"playlist_uri": OTHER, "uris": u(1)}), ("add_playlist_items", {"playlist_uri": OTHER, "uris": u(1)}), ("remove_from_library", {"uri": OTHER}), ("remove_from_library", {"uri": URI}),
           ("update_playlist_details", {"playlist_uri": OTHER, "name": "x"}), ("search", {"prompt": "calm music"}), ("start_playback", {"play_uri": "x"}), ("generate_playlist", {"prompt": "another"}), ("create_playlist", {"name": "x"}),
           ("add_playlist_items", {"playlist_uri": URI, "uris": ["spotify:track:made_up"]}), ("remove_playlist_items", {"playlist_uri": URI, "uris": u(*range(1, 19))}), ("update_playlist_details", {"playlist_uri": URI, "collaborative": True})]
    m, s = maker(tmp_path, NEW + bad)
    m.act("new", "calm study music")
    assert [t for t, _ in s.refused] == [t for t, _ in bad] and len(s.lists[OTHER]) == 3 and len(m.last().songs) == 15


@pytest.mark.parametrize("tool", ["mcp__claude_ai_Gmail__send_message", "Bash", "Write", "mcp__evil__x__mcp__claude_ai_Spotify__query_catalog", "mcp__claude_ai_Spotify_2__query_catalog"])
def test_no_other_tool_gets_through(tool):
    assert Gate().may(tool, {})


def test_waits_while_spotify_puts_it_together(tmp_path, monkeypatch):
    slept = []
    monkeypatch.setattr(pm.Gate.__init__, "__kwdefaults__", {**pm.Gate.__init__.__kwdefaults__, "sleep": slept.append})
    look = ("get_collection_items", {"uri": URI})
    m, _ = maker(tmp_path, [NEW[0], look, look, look], wait=2)
    assert "couldn't add it to your library" in m.act("new", "jazz") and slept == [pm.AGAIN] * 2


@pytest.mark.parametrize("steps, kw, says", [
    ([], {"servers": []}, "Settings, then Connectors"), ([], {"servers": [{"name": "claude.ai Spotify", "status": "needs-auth"}]}, "Settings, then Connectors"), (NEW[:1], {"premium": False}, "Premium"),
    ([], {"fails": ClaudeError("x", "timeout")}, "too long"), ([], {"fails": ClaudeError("x", "limit")}, "get through to Claude"), (NEW[:1], {}, "wasn't ready in time")])
def test_says_what_is_wrong(tmp_path, steps, kw, says):
    m, _ = maker(tmp_path, steps, **kw)
    with pytest.raises(ActionError, match=says):
        m.act("new", "jazz")
    assert m.last() is None and not m.played


def test_what_was_done_by_the_time_it_broke_off_counts(tmp_path):
    m, _ = maker(tmp_path, NEW, fails=ClaudeError("x", "timeout"))
    assert m.act("new", "jazz").startswith("Calm Study: 15 songs")


def test_a_change_that_changes_nothing(tmp_path):
    m, _ = maker(tmp_path, NEW, [])
    with pytest.raises(ActionError, match="haven't made"):
        m.act("change", "less piano")
    m.act("new", "jazz")
    with pytest.raises(ActionError, match="as it is"):
        m.act("change", "less banjo")


def test_made_but_not_playing(tmp_path):
    m, _ = maker(tmp_path, NEW)
    m.play = lambda what: (_ for _ in ()).throw(ActionError("Spotify didn't open."))
    assert m.act("new", "jazz") == "I've made Calm Study: 15 songs, an hour. But it isn't playing yet. Spotify didn't open."


# ---------- among everything else ----------
def test_by_voice_among_everything_else(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    assert "playlist" not in owner(brain, "less piano")
    m, s = maker(tmp_path, NEW, LESS, [("add_playlist_items", {"playlist_uri": URI, "uris": u(3, 6, 9)}), ("remove_playlist_items", {"playlist_uri": URI, "uris": u(50, 51)})])
    brain.playlists.ask, brain.playlists.play, brain.playlists.on_now = s, m.play, lambda: ""
    said = "make me an hour of calm study music"
    assert owner(brain, said) == "-> pc (a playlist to make)"
    reply = brain.answer(said, brain.local_route(said))
    assert reply.text.startswith("Calm Study: 15 songs") and reply.details["local"] == "playlist"
    for other, whose in [("what time is it?", "instant_answer"), ("add this to my calendar", "->"), ("next song", "quick_command media"), ("make it louder", "")]:
        assert "playlist" not in owner(brain, other)
    assert brain.answer("less piano", brain.local_route("less piano")).text.startswith("I took out 3 songs")
    assert "changed the playlist Calm Study" in brain.actions.deeds.items[-1].did
    reply = brain.instant("undo that")
    assert "songs it had before" in reply.text and len(brain.playlists.last().songs) == 15


def test_a_model_can_ask_for_it_too(tmp_path, monkeypatch):
    from jarvis.actions.runner import Action, Plan, planner_prompt

    brain, _ = everything(tmp_path, monkeypatch)
    m, s = maker(tmp_path, NEW)
    brain.playlists.ask, brain.playlists.play = s, m.play
    assert brain.actions.run(Plan(actions=[Action("make_playlist", "new", text="songs like Nights", count=60)])).startswith("Calm Study")
    assert "make_playlist" not in planner_prompt("x", user="sir", name="Jarvis") and "- make_playlist" in planner_prompt("x", user="sir", name="Jarvis", playlists=True)
