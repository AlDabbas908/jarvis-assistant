"""Pipelines Jarvis comes with: Toddle, Spotify and Obsidian vaults."""
import json
import re
import time
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from jarvis.actions import music, playlists
from jarvis.actions.apps import find_vault
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.own_chrome import ChromeError, OwnChrome, _chrome, asked
from jarvis.pipelines import worth_learning
from jarvis.toddle import NotSignedIn, Toddle, ToddleError, _clock, is_mine, subject, understand
from test_actions import FakePC, runner


@pytest.fixture(autouse=True)
def nothing_to_put_back(monkeypatch):
    """What was in front before Spotify is put back there: see test_background.py."""
    monkeypatch.setattr(music, "out_of_the_way", nullcontext)

NOW = datetime(2026, 12, 22, 10, 0)  # a Tuesday
COURSES = ["DP2 - B1 - English A SL (A.B) - 2027", "DP2 - B4 - Physics HL/SL (A.B)- 2027", "DP2 - B5 - Computer Science HL/SL (A.B)",
           "DP2 - B6 - Economics HL/SL (A.B)", "DP2 - B3 - Math AA SL (A.B)", "TOK 1"]


def at(days, hour=23, minute=59):
    return (NOW.replace(hour=hour, minute=minute) + timedelta(days=days)).isoformat()


def task(title, course, due, **kw):
    return {"id": title, "title": title, "course": course, "due": due, "state": "NOT_SUBMITTED", **kw}


ANSWER = {
    "name": "Mohammed", "courses": COURSES, "failed": [], "queries": {"getStudentTasks": "query getStudentTasks { x }"},
    "overdue": [task("Old worksheet", COURSES[1], at(-30)), task("IA draft", COURSES[3], at(-1))],
    "upcoming": [task("Lab report", COURSES[1], at(1)), task("Economics commentary", COURSES[3], at(2, 9, 30)),
                 task("Read chapter 4", COURSES[0], at(1), state="SUBMISSION_NOT_REQUIRED"), task("Essay", COURSES[0], at(9))],
    "lessons": [{"date": "2026-12-22", "start": "12:30", "end": "13:15", "period": "Period 5", "course": COURSES[1], "room": "204"},
                {"date": "2026-12-22", "start": "8:00 AM", "end": "8:45 AM", "period": "Period 1", "course": COURSES[3], "room": "Lab 2"},
                {"date": "2026-12-23", "start": "08:00:00", "end": "08:45:00", "period": "Period 1", "course": COURSES[4], "room": ""}],
    "events": [{"start": at(2, 9), "own": False, "tag": "DP Assessment", "course": "", "label": "DP2-B4 Physics"},
               {"start": at(4, 9), "own": False, "tag": "DP Assessment", "course": "", "label": "DP2-B6 Physics"},
               {"start": at(3, 9), "own": True, "tag": "", "course": COURSES[2], "label": "Paper 1 test"},
               {"start": at(1, 0), "own": False, "tag": "Holiday", "course": "", "label": "Winter Break"}]}


class FakeBrowser:
    def __init__(self, answer=ANSWER):
        self.answer, self.reads, self.opened = answer, [], 0

    def read(self, want):
        self.reads.append(want)
        if isinstance(self.answer, Exception):
            raise self.answer
        return json.loads(json.dumps(self.answer))

    def open(self, url="", sign_in=False):
        self.opened += 1


def with_site(t, site):
    """A Toddle that asks a stand-in instead of the site."""
    t._read, t.chrome = site.read, site
    return t


def toddle(tmp_path, answer=ANSWER, now=NOW):
    return with_site(Toddle(tmp_path, None, now=lambda: now), FakeBrowser(answer))


@pytest.mark.parametrize("said,meant", [
    ("what's due this week?", ("due", "this week")), ("What's due?", ("due", "")), ("Do I have any homework for tomorrow?", ("due", "tomorrow")),
    ("what assignments are due on Sunday", ("due", "sunday")), ("what's due on Toddle tomorrow", ("due", "tomorrow")), ("check Toddle", ("due", "")),
    ("what's overdue", ("overdue", "")), ("any tests coming up?", ("tests", "")), ("when is my next exam", ("tests", "")),
    ("what lessons do I have tomorrow", ("lessons", "tomorrow")), ("what's my timetable", ("lessons", "")), ("what's my next class?", ("next", "")),
    ("sign in to Toddle", ("sign in", "")), ("And what about tomorrow's lessons?", ("lessons", "tomorrow")),
    ("what is homework", None), ("open Toddle", None), ("what's due diligence", None), ("test", None), ("help me with my homework", None),
    ("what do I have tomorrow", None), ("quiz me on physics", None),
])
def test_understands_school_questions(said, meant):
    assert understand(said) == meant


@pytest.mark.parametrize("label,mine", [
    ("DP2-B4 Physics", True), ("DP2-B6 Physics", False), ("CP2-B4 Physics", False), ("Gr12 Psychology Symposium", False), ("Gr10 Maths", False),
    ("DP2-B4+B6: Physics Paper 1", True), ("DP2 Math (All courses and levels)", True), ("DP2-B5 CS", True), ("DP2-B1 English B", False),
    ("DP2-English A HL Essay", False), ("DP2-B4 Physics Paper 3 (HL only)", True), ("DP2-DT HL/SL", False), ("Winter Break", None), ("Gr12 Physics mock", True)])
def test_picks_out_your_own_tests(label, mine):
    assert is_mine(label, COURSES) is mine


def test_subjects_and_times():
    assert [subject(c) for c in COURSES] == ["English", "Physics", "Computer Science", "Economics", "Maths", "TOK"]
    assert subject("DP2 - Uni Counselling 2027") == "Uni Counselling"
    assert _clock("2026-12-22", "1:05 PM") == datetime(2026, 12, 22, 13, 5) and _clock("2026-12-22", "rubbish") is None


def test_what_is_said(tmp_path):
    t = toddle(tmp_path)
    assert t.answer("due", "this week") == ("Two things are due this week: Lab report for Physics, tomorrow; Economics commentary, on Thursday.")
    assert t.answer("due", "tomorrow") == "One thing is due tomorrow: Lab report for Physics at 11:59 PM."
    assert t.answer("due", "friday") == "Nothing is due on Friday."
    assert t.answer("overdue") == "Two things are overdue. IA draft for Economics; Old worksheet for Physics."
    assert t.answer("lessons") == "You have two lessons today: Economics at 8 AM and Physics at 12:30 PM."
    assert t.answer("lessons", "friday") == "You have no lessons on Friday."
    assert t.answer("next") == "Physics at 12:30 PM, in room 204."
    assert t.answer("tests") == "Two tests in the next two weeks: Physics, on Thursday; Paper 1 test for Computer Science, on Friday."
    assert len(t.chrome.reads) == 1  # one look at Toddle answers them all


def test_next_lesson_can_be_tomorrow(tmp_path):
    assert toddle(tmp_path, now=NOW.replace(hour=15)).answer("next") == "Maths at 8 AM tomorrow."


def test_data_for_the_briefing(tmp_path):
    t = toddle(tmp_path)
    with pytest.raises(ToddleError):
        t.due_items(wait=False)  # nothing saved yet, and it mustn't make anyone wait
    items = t.due_items(2)
    assert [(x["title"], x["overdue"]) for x in items] == [("Old worksheet", True), ("IA draft", True), ("Lab report", False), ("Economics commentary", False)]
    assert items[2]["due"] == datetime(2026, 12, 23, 23, 59) and items[2]["id"] == "Lab report"
    assert t.lessons(date(2026, 12, 23))[0]["subject"] == "Maths"
    assert toddle(tmp_path).due_items(2, wait=False) == items  # kept after a restart
    assert "queries" not in json.loads((tmp_path / ".jarvis_toddle.json").read_text())


def test_a_real_school_calendar(tmp_path):
    """What the real site turned out to hold: drafts under the assessment tag, holidays, two classes in one period."""
    event = lambda label, day, tag="DP Assessment", **k: {"start": day, "end": day, "own": False, "tag": tag, "course": "", "label": label, **k}
    lesson = lambda start, course: {"date": "2026-12-23", "start": start, "end": start, "period": "", "course": course, "room": ""}
    t = toddle(tmp_path, {**ANSWER, "overdue": [], "events": [event("DP2-TOK Essay Draft", "2026-12-24"), event("DP2-B4 Physics", "2026-12-24"),
        event("DP2-Math (All courses and levels) Paper 1", "2026-12-26"), event("DP2-CS Paper 1", "2026-12-27", "Grade 12"), event("Physics trip", "2026-12-27", "Events"), event("Winter Break", "2026-12-25", "Holiday", end="2027-01-04"),
        {**event("Test 3 P1&P2", "2026-12-26T10:00:00", "", own=True), "course": COURSES[4]}, event("Submit: first paragraph", "2026-12-24T10:00:00", "", own=True)],
        "lessons": [lesson("08:30:00", COURSES[3]), lesson("08:30:00", COURSES[1]), lesson("09:20:00", COURSES[3]), lesson("09:20:00", COURSES[1]),
                    lesson("10:35:00", COURSES[4])]})
    assert t.answer("tests") == "Three tests in the next two weeks: Physics, on Thursday; Test 3 P1&P2 for Maths, on Saturday; CS Paper 1, on Sunday."
    assert [x["title"] for x in t.deadlines(7)] == ["TOK Essay Draft"]
    assert "The school calendar also has TOK Essay Draft on Thursday." in t.answer("due", "this week")
    assert t.answer("lessons", "tomorrow") == "You have three lessons tomorrow: double Economics or Physics at 8:30 AM and Maths at 10:35 AM."
    assert t.answer("lessons", "friday") == "You have no lessons on Friday: the school calendar says Winter Break."


def test_one_part_missing_is_said_not_hidden(tmp_path):
    t = toddle(tmp_path, {**ANSWER, "lessons": None})
    assert t.answer("due", "tomorrow").startswith("One thing")
    with pytest.raises(ToddleError, match="timetable"):
        t.answer("lessons")


def test_not_signed_in_opens_a_window_to_do_it(tmp_path):
    t = toddle(tmp_path, NotSignedIn("I'm not signed in to Toddle yet."))
    with pytest.raises(ToddleError, match="sign in there once"):
        t.answer("due")
    assert t.chrome.opened == 1 and not t.connected


def school_brain(tmp_path, answer=ANSWER):
    def ask(*a, **k):
        raise AssertionError("no model is needed")
    hands = runner()
    hands.toddle = toddle(tmp_path, answer)
    return Brain(load_config(), ask=ask, actions=hands), hands


def test_school_questions_need_no_model(tmp_path):
    brain, hands = school_brain(tmp_path)
    said = "Hey Jarvis, um, what's due tomorrow?"
    assert brain.instant(said) is None  # Toddle takes a while, so he says something first
    first = brain.answer(said, brain.route(said))
    assert "Lab report" in first.text and first.model == "Toddle"
    assert "Physics at 12:30 PM" in brain.instant("what lessons do I have today").text  # now it's at hand


class MusicPC(FakePC):
    def play_music(self, what, hint=False):
        self.calls.append(("play", what)); return f"Playing {what}."


@pytest.mark.parametrize("said,what", [
    ("play some Drake", "Drake"), ("Play Blinding Lights by The Weeknd", "Blinding Lights by The Weeknd"), ("play my gym playlist on Spotify", "my gym playlist"),
    ("put on songs by Fairuz", "Fairuz"), ("Now play some Frank Ocean on this computer", "Frank Ocean"), ("play Drake on this PC.", "Drake"), ("play music", None), ("play", None), ("play the next song", None), ("play it again", None),
    ("play a video about padel", None), ("play lofi on YouTube", None), ("play chess with me", None), ("play Drake and turn it up", None)])
def test_what_to_play(said, what):
    assert music.wanted(said) == what


@pytest.mark.parametrize("said", ["play trivia", "play a round of trivia", "play twenty questions", "play the second one", "play my voicemail", "play the message from Omar",
                                  "play from the beginning", "put on subtitles", "put on do not disturb", "put on dark mode", "put on the kettle"])
def test_what_is_no_music_isnt_looked_for_in_spotify(said):
    assert music.wanted(said) is None
    assert music.wanted("play Twenty One Pilots") == "Twenty One Pilots" and music.wanted("play Dark Mode on Spotify") == "Dark Mode"


def test_music_plays_at_once_but_games_are_not_music():
    from jarvis.actions.runner import ActionRunner

    pc = MusicPC()
    hands = ActionRunner(pc, None, settle_seconds=0)
    assert hands.quick("Um, could you play some Drake please") == "Playing Drake." and pc.calls == [("play", "Drake")]
    assert hands.quick("play Spotify") is None or ("play", "Spotify") not in pc.calls
    assert hands.quick("play Google Chrome") is None  # an app, so the model decides


def test_says_what_is_playing_when_there_is_more_to_the_request(tmp_path):
    from jarvis.actions.runner import Action, ActionRunner, Plan

    hands = ActionRunner(MusicPC(), None, settle_seconds=0)
    hands.toddle = toddle(tmp_path)
    said = hands.run(Plan(say="Right away.", actions=[Action("play_music", "Drake"), Action("school", "overdue")]))
    assert said.startswith("Playing Drake. Two things are overdue.")


def test_songs_are_only_typed_into_spotify(monkeypatch):
    """If something else comes to the front, the song name must not end up in a chat."""
    pc, front = MusicPC(), iter([7, 7, 7, 9, 9, 9])
    pc.press = lambda k: pc.calls.append(("press", k)); pc.type_text = lambda t: pc.calls.append(("typed", t))
    monkeypatch.setattr(music, "IS_WINDOWS", True); monkeypatch.setattr(music.time, "sleep", lambda s: None)
    monkeypatch.setattr(music, "_windows", lambda: [(7, "Spotify Premium")]); monkeypatch.setattr(music, "_in_front", lambda: next(front))
    with pytest.raises(music.ActionError, match="Another window"):
        music.play(pc, "Drake")
    assert not [c for c in pc.calls if c[0] == "typed"]


def test_an_exact_playlist_is_opened_and_its_own_play_button_pressed(monkeypatch, tmp_path):
    from jarvis.actions.runner import ActionRunner
    from jarvis.pipelines import Pipelines

    title = ["Spotify Premium"]
    pc = MusicPC()
    pc._start = lambda url: pc.calls.append(("start", url))
    pc._powershell = lambda script, timeout: (pc.calls.append(("pressed", "'Gym' in 7" if "'Gym'" in script and "[IntPtr]7" in script else script)),
                                              title.__setitem__(0, "Drake - Passionfruit"), "pressed\n")[-1]
    pc.play_music = lambda what, hint=False: music.play(pc, what)
    monkeypatch.setattr(music, "IS_WINDOWS", True); monkeypatch.setattr(music.time, "sleep", lambda s: None)
    monkeypatch.setattr(music, "_windows", lambda: [(7, title[0])])
    address = "spotify:playlist:" + "a1B2" * 5 + "c3"
    (tmp_path / "pipelines.json").write_text(json.dumps({"pipelines": [{"name": "gym time", "kind": "play_music", "taught": True, "instant": True,
        "triggers": ["pump it up"], "steps": [{"tool": "play_music", "target": f"Gym {address}"}]}]}), encoding="utf-8")
    p, steps = Pipelines(tmp_path / "pipelines.json").instant_steps("Hey Jarvis, pump it up!")
    from jarvis.actions.runner import Plan
    assert ActionRunner(pc, None, settle_seconds=0).run(Plan(actions=steps)) == "Playing Gym, starting with Passionfruit by Drake."
    assert pc.calls == [("start", address), ("pressed", "'Gym' in 7")]
    title[0] = "Spotify Premium"; pc._powershell = lambda script, timeout: ""
    monkeypatch.setattr(music, "_in_front", lambda: 7)
    with pytest.raises(music.ActionError, match="couldn't find its Play button"):
        music.play(pc, "https://open.spotify.com/playlist/" + "a1B2" * 5 + "c3?si=x")


LIBRARY = ["Liked Songs Pinned Downloaded Playlist • Mo", "trk3 Downloaded Playlist • Mo", "trk2 Playlist • Mo", "Graduation Album • Kanye West", "Drake Artist",
           "Gym Mix Playlist • Mo", "Zaids playlist Playlist • Mo", "My Playlist #7 Playlist • Mo", "Best of Fairuz Playlist • Sara", "rock Playlist • Mo", "best Playlist • Mo"]


@pytest.mark.parametrize("heard,meant", [
    ("the TRK3 playlist", "trk3"), ("TR3 playlist", "trk3"), ("T R K three playlist", "trk3"), ("my playlist called trk 2", "trk2"), ("the TRJ 3 playlist", "trk3"),
    ("my jim mix playlist", "Gym Mix"), ("Zaid's playlist", "Zaids playlist"), ("my playlist seven", "My Playlist #7"), ("the Fairuz playlist", "Best of Fairuz"),
    ("my liked songs", "Liked Songs"), ("the TRK playlist", ["trk3", "trk2"]), ("trk 4 playlist", []), ("jazz playlist", []), ("the Drake playlist", [])])
def test_your_own_playlist_by_name(heard, meant):
    names = playlists.names_in(LIBRARY)
    assert "Graduation" not in names and "Drake" not in names
    assert playlists.find(playlists.bare(heard), names) == ((meant, []) if isinstance(meant, str) else (None, meant))


def test_a_playlist_named_in_another_alphabet():
    names = ["أغاني قديمة", "Музыка", "夜の散歩", "Smørrebrød", "Gym Mix"]
    assert [playlists.find(playlists.bare(f"my {n} playlist"), names) for n in names] == [(n, []) for n in names]
    assert playlists.find("jazz", names) == (None, [])


def test_songs_from_a_playlist_are_that_playlist(monkeypatch, tmp_path):
    pc = spotify(monkeypatch, tmp_path)
    for said in ("play some music from my gym mix playlist", "play something from the Gym Mix playlist", "play a few songs off my gym mix playlist"):
        assert music.play(pc, music.wanted(said)).startswith("Playing Gym Mix")


@pytest.mark.parametrize("said,what", [
    ("play the TRK3 playlist", "the TRK3 playlist"), ("put my gym playlist on", "my gym playlist"), ("start my gym playlist", "my gym playlist"), ("start my gym session", None),
    ("play my playlist called old and new", None), ("play my that one playlist on Spotify", "my that one playlist")])
def test_playlists_are_music(said, what):
    assert music.wanted(said) == what


def spotify(monkeypatch, tmp_path, library=LIBRARY, covered=False):
    title, pc = ["Spotify Premium"], MusicPC()
    pc.cache_file = tmp_path / ".jarvis_apps.json"

    def powershell(script, timeout):
        if "$seen" in script:
            pc.calls.append("library")
            return "\n".join(library[:3] if covered and ("searched", "Spotify") not in pc.calls else ["whole", *library])
        pc.calls.append(("pressed", re.search(r"\$row = '(.*)'", script)[1]))
        title[0] = "Drake - Passionfruit"
        return "pressed"
    pc._powershell = powershell
    pc.open = lambda what: pc.calls.append(("searched", what)) or what
    monkeypatch.setattr(music, "IS_WINDOWS", True); monkeypatch.setattr(music.time, "sleep", lambda s: None)
    monkeypatch.setattr(music, "_windows", lambda: [(7, title[0])]); monkeypatch.setattr(music, "_in_front", lambda: 9)
    return pc


def test_a_named_playlist_is_played_from_the_library(monkeypatch, tmp_path):
    pc = spotify(monkeypatch, tmp_path)
    assert music.play(pc, "the TR3 playlist") == "Playing trk3, starting with Passionfruit by Drake."
    assert pc.calls == ["library", ("pressed", "trk3")]
    pc.calls.clear()
    assert music.play(pc, "rock").startswith("Playing rock") and pc.calls == [("pressed", "rock")]  # known by now
    assert music.play(pc, "trk three", hint=True).startswith("Playing trk3")  # "no, my playlist called..."


def test_asking_for_a_playlist_never_plays_a_song(monkeypatch, tmp_path):
    pc = spotify(monkeypatch, tmp_path)
    for what, says in [("my jazz playlist", "can't find a playlist called jazz"), ("the trk 4 playlist", "The closest is trk3"), ("my trk playlist", "Which playlist: trk3 or trk2"),
                       ("my playlist", "Which playlist")]:
        with pytest.raises(music.ActionError, match=says):
            music.play(pc, what)
    assert not [c for c in pc.calls if c[0] == "pressed"]
    with pytest.raises(music.ActionError, match="couldn't read your Spotify library"):
        music.play(spotify(monkeypatch, tmp_path, []), "my jazz playlist")


def test_playlists_out_of_sight_are_found_too(monkeypatch, tmp_path):
    """While another window covers Spotify it only shows the top of the library."""
    pc = spotify(monkeypatch, tmp_path, covered=True)
    assert music.play(pc, "my trk3 playlist").startswith("Playing trk3") and ("searched", "Spotify") not in pc.calls  # in sight: left where it is
    assert music.play(pc, "my jim mix playlist").startswith("Playing Gym Mix") and ("searched", "Spotify") in pc.calls
    assert "best" in json.loads((tmp_path / ".jarvis_playlists.json").read_text(encoding="utf-8"))


def test_a_playlist_is_not_mistaken_for_a_song_the_first_time(monkeypatch, tmp_path):
    pc = spotify(monkeypatch, tmp_path, covered=True)
    assert music.play(pc, "rock").startswith("Playing rock")


def test_presses_play_again_if_it_did_not_take(monkeypatch, tmp_path):
    pc = spotify(monkeypatch, tmp_path)
    first, real = [True], pc._powershell

    def powershell(script, timeout):
        if "$seen" not in script and first:
            first.pop()
            return "pressed"
        return real(script, timeout)
    pc._powershell = powershell
    assert music.play(pc, "my rock playlist") == "Playing rock, starting with Passionfruit by Drake."


def test_other_music_is_still_searched_for(monkeypatch, tmp_path):
    pc = spotify(monkeypatch, tmp_path)
    with pytest.raises(music.ActionError, match="to the front"):
        music.play(pc, "Drake")
    assert ("searched", "Spotify") in pc.calls and not [c for c in pc.calls if c[0] == "pressed"]


def test_ready_made_ones_are_not_learned_again():
    assert not worth_learning([{"tool": "school", "target": "due"}]) and not worth_learning([{"tool": "play_music", "target": "Drake"}])
    assert worth_learning([{"tool": "play_music", "target": "lofi"}, {"tool": "open", "target": "Word"}])


@pytest.mark.parametrize("said,site", [
    ("open your Chrome", ""), ("open Gmail in your own Chrome", "Gmail"), ("sign in to Gmail", "Gmail"), ("log me in to my Google Drive", "Google Drive"),
    ("open YouTube on your browser", "YouTube"), ("open Chrome", None), ("open Gmail", None), ("open my school profile", None)])
def test_his_own_chrome_is_used_only_when_asked_for(said, site):
    assert asked(said) == site


def test_signing_in_opens_his_own_chrome():
    hands = runner()
    hands.chrome = type("C", (), {"seen": [], "open": lambda self, url="", **k: self.seen.append(url)})()
    assert "stays signed in" in hands.quick("Hey Jarvis, could you open YouTube in your Chrome please")
    assert hands.quick("open your Chrome") and hands.chrome.seen == ["https://www.youtube.com", ""]
    assert "own Chrome" not in (hands.quick("open YouTube") or "")


def test_closing_chrome_means_yours_not_his(monkeypatch, tmp_path):
    from jarvis import own_chrome
    from jarvis.actions import pc

    proc = lambda pid, *args: type("P", (), {"pid": pid, "info": {"name": "chrome.exe", "cmdline": ["chrome.exe", *args]}})()
    his, yours, killed = proc(1, f"--user-data-dir={tmp_path}"), proc(2), []
    monkeypatch.setattr(own_chrome, "_main_processes", lambda image: [his, yours])
    monkeypatch.setattr(pc, "match_processes", lambda want, running: ["chrome.exe"])
    monkeypatch.setattr(pc.subprocess, "run", lambda args, **k: killed.append(args) if args[0] == "taskkill" else 1 / 0)  # not the app list
    monkeypatch.setattr(pc.WindowsPC, "refresh_apps", lambda self: [])
    monkeypatch.setattr(pc.WindowsPC, "_need_windows", lambda self: None)
    p = pc.WindowsPC()
    p.own_chrome = OwnChrome(tmp_path, chrome="/x/chrome.exe")
    p.close("chrome")
    assert killed == [["taskkill", "/PID", "2"]]
    monkeypatch.setattr(own_chrome, "_main_processes", lambda image: [his])
    assert p.running("chrome") == []


def test_a_window_in_use_is_not_closed_to_read(tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.own_chrome._no_windows", lambda process: False)
    c = OwnChrome(tmp_path, chrome="x")
    c._window = type("P", (), {"poll": lambda self: None})()
    with pytest.raises(ChromeError, match="Close it"):
        with c.page():
            pass


@pytest.mark.parametrize("said,name", [("my physics vault", "Physics"), ("econ notes", "Economics"), ("maths vault", "Math AA"), ("TOK vault", "TOK"),
                                       ("spotify", None), ("release notes", None), ("sticky notes", None), ("physics", None)])
def test_vaults(tmp_path, said, name):
    listed = tmp_path / "obsidian.json"
    paths = [r"C:\Vaults\Physics\Physics", r"C:\Vaults\Economics", r"C:\Vaults\Math AA\Math AA", "/v/TOK/"]
    listed.write_text(json.dumps({"vaults": {f"id{i}": {"path": p} for i, p in enumerate(paths)}}))
    found = find_vault(said, listed)
    assert (found and found[0]) == name
    if name == "Physics":
        assert found[1] == "obsidian://open?vault=id0"


# ---------- the real toddle.js in a real Chrome, against a stand-in site ----------
SITE = Path(__file__).with_name("toddle_site.html")
CHROME = _chrome() or next((p for p in ["/opt/pw-browsers/chromium"] if Path(p).is_file()), None)


@pytest.fixture
def site():
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            got.append(self.path)
            page = SITE.read_bytes() if self.path == "/" else b"User-agent: *"
            self.send_response(200); self.send_header("content-type", "text/html" if self.path == "/" else "text/plain"); self.end_headers()
            self.wfile.write(page)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            got.append((body["operationName"], self.headers["authorization"], self.headers["x-tod-source"], body["query"]))
            answers = {"getUserCourses": {"courses": [{"id": "c1", "title": COURSES[1], "academicYears": [{"id": "y", "isCurrentAcademicYear": True}]}]},
                       "getStudentTasks": {"tasks": {"edges": [{"item": {"id": "s1", "assignment": {"content": {"title": {"value": "Lab report"}},
                                           "deadline": "2026-12-23T20:59:00.000Z", "course": {"title": COURSES[1]}}}}]}},
                       "getCalendarEventTags": {"calendarEventTags": [{"id": "t"}]}, "getCalendarEventsDataQuery": {"calendarEvents": []},
                       "getTeacherTimetablePeriods": {"enrolledPeriodsV2": []}}
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"data": {"node": answers[body["operationName"]]}}).encode())

        def log_message(self, *a): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", got
    server.shutdown()


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_reads_through_a_real_browser(tmp_path, site, request):
    pytest.importorskip("websocket")
    url, got = site
    t = Toddle(tmp_path, OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]), site=url)
    request.addfinalizer(t.chrome.let_go)
    assert [x["title"] for x in t.data()["upcoming"]] == ["Lab report"]
    asked = [g for g in got if isinstance(g, tuple)]
    assert {a[0] for a in asked} >= {"getUserCourses", "getStudentTasks", "getTeacherTimetablePeriods"}
    assert all(a[1:3] == ("Bearer pretend", "WEB") and a[3].startswith("query ") for a in asked)
    assert "pretend" not in (tmp_path / ".jarvis_toddle.json").read_text() + (tmp_path / ".jarvis_toddle_queries.json").read_text()
    got.clear(); t._data = None
    started = time.time()
    t.data()  # the second time the whole site needn't load
    assert "/" not in got and "/robots.txt" in got and time.time() - started < 10


@pytest.mark.parametrize("said, name", [
    ("look on Toddle for the deadline and draft for the TOK essay and stuff and put it up here", "tok essay"), ("when is my TOK essay due?", "tok essay"),
    ("check Toddle for my CS IA final", "cs ia final"), ("look on Toddle for anything new", None), ("when is my draft email going", None)])
def test_one_thing_looked_up_on_toddle(said, name):
    from jarvis.toddle import understand
    got = understand(said)
    assert (got == ("find", name)) if name else (not got or got[0] != "find")


def test_overdue_work_is_not_brought_up_beside_what_is_to_come(tmp_path):
    from jarvis.toddle import Toddle
    at = lambda days: (datetime.now() + timedelta(days=days)).isoformat()
    task = {"id": "1", "title": "TOK Essay Outline", "course": "DP2-TOK 1", "due": at(-50), "state": "OVERDUE"}
    data = {"courses": ["DP2-TOK 1"], "overdue": [task], "upcoming": [], "events": [{"start": at(15), "own": False, "tag": "DP Assessment", "course": "", "label": "DP2-TOK Essay Draft"}]}
    said = with_site(Toddle(tmp_path, None), FakeBrowser(data)).answer("find", "TOK essay")
    assert "TOK Essay Draft is due" in said and "Outline" not in said


class _SeenChrome:
    """His own Chrome, noting what it is opened at and whether only to sign in."""
    chrome = "chrome"

    def __init__(self, folder):
        self.folder, self.seen = folder, []

    def open(self, url="", *, sign_in=False):
        self.seen.append((url, sign_in))


def _with_web_mail(folder):
    from jarvis.web_mail import WebMail, WebOutlook

    hands = runner()
    hands.chrome = _SeenChrome(folder)
    hands.outlook = WebOutlook(mail=WebMail(hands.chrome))
    return hands


@pytest.mark.parametrize("said", ["sign in to my email", "open Outlook in your Chrome", "log in to my Outlook email", "open my inbox in your browser"])
def test_their_email_opens_in_his_own_chrome_without_asking_for_its_address(tmp_path, said):
    hands = _with_web_mail(tmp_path)
    assert "stays signed in" in hands.quick(said)
    assert hands.chrome.seen == [("https://outlook.office.com/mail/", True)]


def test_a_personal_accounts_email_opens_where_it_is(tmp_path):
    hands = _with_web_mail(tmp_path)
    hands.outlook.mail._found_at("https://outlook.live.com")
    hands.quick("sign in to my email")
    assert hands.chrome.seen == [("https://outlook.live.com/mail/", True)]


def test_with_the_classic_outlook_only_outlook_by_name_is_a_site(tmp_path):
    hands = runner()
    hands.chrome = _SeenChrome(tmp_path)
    assert hands._site("Outlook") == "https://outlook.office.com/mail/" and hands._site("my email") is None  # it may be Gmail


@pytest.mark.parametrize("site,only_to_sign_in", [
    ("https://outlook.com", True), ("https://www.outlook.com/mail", True), ("https://outlook.live.com/mail/", True), ("outlook web", True), ("Toddle", True),
    ("WhatsApp web", True), ("Gmail", False), ("https://notoutlook.com", False), ("https://outlook.com.example.org", False), ("", False)])
def test_a_window_at_a_site_he_reads_may_be_closed_to_read_it(tmp_path, site, only_to_sign_in):
    from jarvis.actions.runner import Action, Plan

    hands = _with_web_mail(tmp_path)
    hands.run(Plan("", [Action("own_chrome", site)]))
    assert [s for _, s in hands.chrome.seen] == [only_to_sign_in]


def test_only_a_window_that_was_opened_counts_as_signing_in_again(tmp_path):
    hands = _with_web_mail(tmp_path)
    mail = hands.outlook.mail
    assert hands.would("sign in to my email") and not mail._asked_to_sign_in
    hands.quick("open Toddle in your Chrome")
    assert not mail._asked_to_sign_in
    hands.quick("sign in to my email")
    assert mail._asked_to_sign_in
