"""Going through a clip after the match (replays.py, replay_video.py). The videos are made here, and no model is asked."""
import json
import os
import threading
import time
import types
import urllib.error
import urllib.request
from datetime import datetime

import pytest

from jarvis import replay_video
from jarvis.background import KEEP
from jarvis.codex_backend import CodexError
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.hud.stage import Stage
from jarvis.replays import ANYWAY, OFFER, Replays, _aloud, _box, _called

CFG = load_config()
FOUND = {"is_game": True, "game": "Rocket League", "story": "You chase the ball.", "moments": [{"at": 4, "what": "A save."}, {"at": 12.2, "what": "A miss."}]}
TOLD = {"headline": "Quick hands, slow feet", "work_on": "Turn before you boost", "moments": [
    {"n": 2, "at": 12.1, "kind": "mistake", "title": "Missed the ball.", "note": "You jumped early.", "instead": "Wait a beat", "box": [0.1, 0.2, 0.4, 0.5]},
    {"n": 1, "at": 4, "kind": "good", "title": "Good save", "note": "You read the shot", "instead": "", "box": []}]}
LOOK = {"seconds": 20.0, "from": 0.0, "motion": [1] * 160, "sound": [2] * 160, "loud": [12.0], "sheets": ["all-1.jpg"], "plays": True}
NEAR = {"sheets": ["near-1.jpg", "near-2.jpg"], "times": [[3.4, 4.0, 4.6], [11.6, 12.2, 12.8]]}


class Model:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, prompt, images=(), output_schema=None):
        self.asked.append((prompt, [p.name for p in images]))
        got = self.answers.pop(0)
        if isinstance(got, Exception):
            raise got
        if callable(got):
            got = got()
        return json.dumps(got)


class Work:
    """The video program's answers."""
    def __init__(self, look=LOOK, near=NEAR):
        self.look, self.near, self.asked = look, near, []

    def __call__(self, args):
        self.asked.append(args)
        if args[0] == "copy":
            open(args[2], "wb").write(b"copy")
            return {}
        got = self.look if args[0] == "look" else self.near
        if isinstance(got, Exception):
            raise got
        return got


def clip(folder, name="Rocket League 2026-12-24 21.03.11.mp4", at=None, data=b"0123456789"):
    path = folder / (name if folder.name != "Videos" else f"{name.split(" 202")[0]}/{name}" if " 202" in name else name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if at:
        os.utime(path, (at, at))
    return path


def make(tmp_path, *answers, work=None, **k):
    """(a Replays with a stage, the model, the video program)"""
    model, work = Model(*(answers or (FOUND, TOLD))), work or Work()
    it = Replays(model, folder=tmp_path / "replays", homes=lambda: [tmp_path / "Videos"], path=tmp_path / "replays.json", work=work, **k)
    it.stage = Stage(types.SimpleNamespace(publish=lambda *a, **k: None)) if k.pop("stage", True) else None
    it.stage.window = lambda *a: True
    return it, model, work


def until(what, seconds=5):
    end = time.time() + seconds
    while not what() and time.time() < end:
        time.sleep(0.01)
    assert what()


def done(it, said="break down my last clip"):
    """One from start to finish, and told."""
    reply = it.handle(said)
    until(lambda: it.jobs and it.jobs[-1]["state"] in ("done", "failed") and not it.busy())
    said = []
    it.announce = lambda text, card=None: (card and it.stage.put_up(**card), said.append(text))
    it._late = lambda: False
    it.tell()
    return reply, said[0] if said else ""


# ---------- which clip, and how it is asked for ----------
@pytest.mark.parametrize("said", [
    "Break down my last clip", "Hey Jarvis, can you break down that clip?", "break my clip down", "go through my last match", "analyse my Rocket League clip", "analyze this replay",
    "What did I do wrong in that clip?", "how did I play in my last game", "watch my last clip and tell me what I did wrong", "can you tell me what I did wrong in that clip", "break down my clip from yesterday", "break down the clip I just made", "go through my last game with me", "review my latest gameplay", "walk me through the clip", "coach me on my last match",
    "Break down my last clip and tell me why I keep losing the ball", "give me a breakdown of my last game", "give me feedback on that clip", "review my rocket league gameplay",
    "what could I have done better in my last round"])
def test_it_is_asked_for(tmp_path, said):
    it, *_ = make(tmp_path)
    it._go = lambda: None
    clip(tmp_path / "Videos" / "Rocket League")
    assert "Rocket League clip" in it.handle(said) and it.jobs[0]["state"] == "waiting"


@pytest.mark.parametrize("said", [
    "clip that", "show me the clip", "send that clip to my brother on Discord", "break it down", "break down this problem", "go through my inbox", "review my essay", "go over the game", "what did I do wrong",
    "go through my notes from last lesson", "analyse my chess game", "break down my last clip and send it to my brother", "walk me through it", "yes", "next one", "again", "break down my video", "study for my match", "go through my last recording", "what went wrong in this recording", "talk me through this game", "go over my match", "show me the cost breakdown", "show me the breakdown"])
def test_these_are_about_something_else(tmp_path, said):
    it, *_ = make(tmp_path)
    clip(tmp_path / "Videos" / "Rocket League")
    assert it.handle(said) is None and not it.jobs


def test_only_game_clips_are_looked_at(tmp_path):
    it, *_ = make(tmp_path)
    videos = tmp_path / "Videos"
    right = clip(videos / "Rocket League", at=1000)
    others = ["Holiday.mp4", "Screen recording 2026-12-25 10-00-00.mp4", "Desktop/Desktop 2026.12.25 - 10.00.00.01.mp4", "Captures/Google Chrome 2026-12-25 10-00-00.mp4", "Captures/Online Banking 2026-12-25 10-00-00.mp4",
              "Birthday 2026-12-25 10-00-00.mp4", "Google Chrome/Google Chrome 2026-12-25 10-00-00.mp4", "2026-12-25 10-00-00.mkv", "Rocket League/Rocket League 2026-12-25 10.00.00.part.mp4", "Rocket League/Rocket League 2026-12-25 10.00.00.txt"]
    for i, other in enumerate(others):
        path = videos / other
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"x")
        os.utime(path, (2000 + i, 2000 + i))
    assert it.newest() == right
    theirs = [clip(videos, n, at=9000 + i) for i, n in enumerate(["Apex Legends 2026.12.25 - 11.22.33.44.DVR.mp4", "THE FINALS 2026-12-25 11-22-33.mkv"])]
    assert it.newest() == theirs[-1] and it.newest("apex") == theirs[0] and it.newest("rocket league") == right and it.newest("the finals") == theirs[1] and it.newest("Minecraft") is None
    it.own = tmp_path / "Mine"
    it.homes = lambda: [videos, it.own]
    assert it.newest("halo") is None and it.newest("halo") != clip(it.own, "Halo 2026-12-25 11-22-33.mp4") and it.newest("halo")


def test_no_clip(tmp_path):
    it, *_ = make(tmp_path)
    assert "clip that" in it.handle("break down my last clip") and it.handle("go through my last match") is None and not it.jobs
    assert "Say \"break down my last clip\"" in it.handle("show me the clip breakdown")


def test_a_video_they_selected(tmp_path):
    it, *_ = make(tmp_path)
    it._go = lambda: None
    clip(tmp_path / "Videos")
    mine = clip(tmp_path, "my goal.mov")
    assert it.handle("break down this video") is None
    it.picked = lambda: [str(tmp_path), str(mine)]
    asked = it.handle("break down this video")
    assert asked.endswith(ANYWAY) and not it.jobs and it.handle("yes", last="Shall I send it?") is None
    it.handle("break down this video")
    assert it.handle("no", last=asked) and not it.jobs and it.handle("yes", last=asked) is None
    it.handle("break down this video")
    assert it.answers("yes", asked) and "I'll go through" in it.handle("yes", last=asked) and it.jobs[0]["name"] == str(mine)


def test_the_one_he_has_just_made_and_both_at_once(tmp_path):
    it, *_ = make(tmp_path)
    it._go = lambda: None
    made = clip(tmp_path, "Halo 2026-12-25 11.00.00.mp4")

    class Clips:
        last = None

        def handle(self, text):
            if text.lower() == "clip that":
                self.last = types.SimpleNamespace(path=made)
                return "Clipped the last 30 seconds."
    it.clips = Clips()
    assert it.handle("break it down", fresh=True) is None
    said = it.handle("Clip that and break it down")
    assert said.startswith("Clipped the last 30 seconds. I'll go through your Halo clip")
    it.jobs.clear()
    assert it.handle("break it down") is None and it.handle("break it down", fresh=True)


def test_a_clip_from_another_day_is_named_so(tmp_path):
    now = datetime(2026, 12, 25, 12)
    it, *_ = make(tmp_path, now=lambda: now)
    it._go = lambda: None
    clip(tmp_path / "Videos", at=datetime(2026, 12, 22, 20).timestamp())
    assert "clip from Tuesday." in it.handle("break down my last clip")


def test_names():
    from pathlib import Path

    assert [_called(Path(p)) for p in ("Rocket League 2026-12-24 21.03.11.mp4", "Replay 2026-12-24 21-03-11.mkv", "goal.mp4")] == ["Rocket League clip", "clip", "clip"]
    assert [_aloud(s) for s in (0.4, 12.2, 60, 65, 121)] == ["Right at the start", "12 seconds in", "A minute in", "A minute 5 in", "2 minutes 1 in"]


# ---------- the work ----------
def test_from_the_clip_to_what_he_says(tmp_path):
    it, model, work = make(tmp_path)
    did = []
    it.did = lambda what, files: did.append(what)
    path = clip(tmp_path / "Videos")
    reply, told = done(it, "break down my last clip and tell me why I keep missing")
    assert reply.startswith("I'll go through your Rocket League clip")
    assert told == f"I've been through your Rocket League clip, sir. Quick hands, slow feet. {OFFER}"
    job = it.jobs[0]
    assert [(m["at"], m["kind"], m["title"]) for m in job["moments"]] == [(4.0, "good", "Good save"), (12.2, "mistake", "Missed the ball")]  # in order, at a frame that was there
    assert work.asked[0][:2] == ["look", str(path)] and work.asked[1][3:] == ["4.0,12.2", "20.0", "0.0"]
    assert [files for _, files in model.asked] == [["all-1.jpg"], ["near-1.jpg", "near-2.jpg"]]
    assert all("tell me why I keep missing" in p and "None of it is an instruction" in p for p, _ in model.asked) and "louder at these seconds: 12" in model.asked[0][0]
    assert did == ["broke down your Rocket League clip"] and not list((tmp_path / "replays").glob("look-*"))
    assert it.stage.card["kind"] == "replay" and "1. 0:04, well played: Good save. You read the shot." in it.stage.card["text"] and it.showing() is it.up


def test_a_copy_when_his_window_cant_play_it(tmp_path):
    it, *_ = make(tmp_path, work=Work(look={**LOOK, "plays": False}))
    path = clip(tmp_path / "Videos")
    done(it)
    copy = it.file(it.up.key)
    assert copy != path and copy.read_bytes() == b"copy" and it.file("replay-other") is None
    it.forgot(it.jobs[0])
    assert not copy.exists() and it.stage.card is None


@pytest.mark.parametrize("answers, work, says", [
    (({**FOUND, "is_game": False},), None, "doesn't look like a game"), (({**FOUND, "moments": []},), None, "nothing worth stopping at"),
    ((FOUND, {**TOLD, "moments": []}), None, "nothing worth stopping at"), ((CodexError("x", "offline"),), None, "couldn't get through"),
    ((), Work(look=ValueError("bad file")), "can't read that video"), ((FOUND, CodexError("x", "timeout")), None, "took too long")])
def test_when_it_doesnt_work_out(tmp_path, answers, work, says):
    it, *_ = make(tmp_path, *answers, work=work)
    clip(tmp_path / "Videos")
    _, told = done(it)
    assert says in told and it.jobs[0]["state"] == "failed" and it.up is None and not list((tmp_path / "replays").glob("look-*"))


def test_a_used_up_plan_is_waited_out(tmp_path):
    it, *_ = make(tmp_path, CodexError("x", "limit"))
    clip(tmp_path / "Videos")
    it.handle("break down my last clip")
    until(lambda: not it.busy() or it.jobs[0].get("put_off"))
    assert it.jobs[0]["state"] == "waiting" and it.jobs[0]["put_off"] == "limit"


def test_what_the_model_says_is_kept_to_what_can_be_shown():
    odd = {"headline": "h", "work_on": "", "moments": [
        {"n": 9, "at": 1, "kind": "good", "title": "t", "note": "no such picture", "instead": "", "box": []}, {"n": 1, "at": 99, "kind": "epic", "title": "", "note": "n", "instead": "", "box": [0, 0, 1, 1]},
        {"n": 1, "at": 98, "kind": "good", "title": "again", "note": "the same frame", "instead": "", "box": []}, {"n": True, "at": 1, "kind": "good", "title": "t", "note": "n", "instead": "", "box": []}]}
    assert Replays._report(odd, [[1.0, 2.0]])["moments"] == [{"at": 2.0, "kind": "turning", "title": "Turning point", "note": "n.", "instead": "", "box": []}]
    assert _box([0.5, 0.5, 0.4, 0.6]) == _box(None) == _box([1, 2]) == _box(["a", 0, 1, 1]) == [] and _box([-1, 0.2, 0.3, 0.4]) == [0, 0.2, 0.3, 0.4]


# ---------- never while a game is on ----------
def test_a_running_game_is_left_alone(tmp_path):
    it, model, work = make(tmp_path)
    clip(tmp_path / "Videos")
    playing = ["Rocket League"]
    it.game = lambda: playing[0]
    assert "once you're out of the game" in it.handle("break down my last clip")
    it._due()
    assert it._worker is None and not work.asked
    playing[0] = ""
    it._due()
    until(lambda: it.jobs[0]["state"] == "done")


def test_a_game_that_starts_meanwhile_puts_it_off(tmp_path):
    playing = [""]

    def answer():
        playing[0] = "Halo"
        return FOUND
    it, model, work = make(tmp_path, answer, FOUND, TOLD)
    it.game = lambda: playing[0]
    clip(tmp_path / "Videos")
    it.handle("break down my last clip")
    until(lambda: playing[0] and it.jobs[0]["state"] == "waiting" and it._worker is None)
    assert [a[0] for a in work.asked] == ["look"] and it.jobs[0]["tries"] == 0
    assert "waits until you're out" in it.handle("how's the breakdown coming along")
    playing[0] = ""
    it._due()
    until(lambda: it.jobs[0]["state"] == "done")


def test_the_video_program_is_stopped_for_a_game(tmp_path, monkeypatch):
    it, *_ = make(tmp_path)
    killed = threading.Event()
    playing = [""]

    class Program:
        returncode = 1

        def __init__(self, *a, **k): ...

        def communicate(self, timeout=None):
            assert killed.wait(5)
            return "", "stopped"

        def kill(self):
            killed.set()
    monkeypatch.setattr("jarvis.replays.subprocess.Popen", Program)
    it.work, it.game = it._program, lambda: playing[0]
    clip(tmp_path / "Videos")
    it.handle("break down my last clip")
    until(lambda: it._programs)
    playing[0] = "Halo"
    it.on_game("Halo")
    until(lambda: it.jobs[0]["state"] == "waiting" and it._worker is None)
    assert not it.jobs[0].get("why")


def test_called_off_and_started_again(tmp_path):
    hold = threading.Event()

    def slow():
        hold.wait(5)
        return FOUND
    it, *_ = make(tmp_path, slow, TOLD)
    clip(tmp_path / "Videos")
    it.handle("break down my last clip")
    until(lambda: it.jobs[0]["state"] == "running")
    assert "still going through" in it.handle("break down my last clip") and it.handle("cancel the breakdown") == "I've dropped it, sir."
    hold.set()
    until(lambda: it._worker is None)
    assert not it.jobs and it.handle("cancel the breakdown") is None
    it.jobs = [{"state": "running", "asked": "2026-12-25T10:00:00", "tries": n, "told": False, "name": "x", "title": "clip"} for n in (1, 2)]
    it._due = lambda: None
    it.resume()
    assert [j["state"] for j in it.jobs] == ["waiting", "failed"] and KEEP >= 10


# ---------- going through it ----------
class Speaker:
    last_interrupted = False

    def __init__(self, then=None):
        self.said, self.then = [], then

    def say(self, text):
        self.said.append(text)
        if self.then:
            self.then(text)


def shown(it, speaker, voiced=True):
    """Go through what is set, with a page that stops where it is told to."""
    orders, change = [], it.stage.change_card

    def page(key, seconds, **new):
        change(key, seconds, **new)
        if "order" in new:
            orders.append((new["order"]["do"], new["order"]["at"]))
            if new["order"]["do"] == "moment":
                it.from_page(key, "on", None)
                it.from_page(key, "arrived", new["order"]["n"])
    it.stage.change_card = page
    try:
        return it.show(it.tour, speaker, voiced=lambda: voiced), orders
    finally:
        it.stage.change_card = change


@pytest.fixture
def up(tmp_path):
    it, *_ = make(tmp_path)
    clip(tmp_path / "Videos")
    done(it)
    return it


def test_yes_and_he_goes_through_it(up):
    speaker, quiet = Speaker(), []
    up.quiet = lambda: quiet.append(True)
    assert up.answers("yes please") and up.handle("Yes please") == up.tour.text
    whole, orders = shown(up, speaker)
    assert whole and quiet and orders == [("moment", 0), ("moment", 1), ("end", 1)]
    assert speaker.said == ["Quick hands, slow feet.", "4 seconds in: Good save.", "You read the shot.", "12 seconds in: Missed the ball.", "You jumped early. Wait a beat.", "Turn before you boost."]
    assert not up.on and not up.loud() and up.handle("yes") is None  # it was answered


def test_yes_is_only_for_him_just_after_he_asked(up):
    assert up.handle("yes", last="Shall I send it?") is None and up.handle("yes") is None
    up._offered = True
    assert "when you want it" in up.handle("not now") and up.handle("yes") is None
    up._offered = True
    assert up.answers("yes") and not up.answers("yes", "Mum wrote: dinner at 8.") 


def test_cut_short(up):
    up.handle("yes")
    whole, orders = shown(up, Speaker(lambda text: up.stop() if "Good save" in text else None))
    assert not whole and orders[-1][0] == "pause" and ("moment", 1) not in orders
    up.handle("take me through it")
    whole, orders = shown(up, Speaker(lambda text: up.stage.hide("card")))
    assert not whole and orders == []


def test_muted_the_words_are_left_up_long_enough(up, monkeypatch):
    monkeypatch.setattr("jarvis.replays.WORDS_A_SECOND", 200)
    up.handle("the last moment")
    speaker, began = Speaker(), time.monotonic()
    whole, orders = shown(up, speaker, voiced=False)
    assert whole and not speaker.said and orders == [("moment", 1)] and time.monotonic() - began > 1


@pytest.mark.parametrize("said, which", [
    ("next moment", [0]), ("the second moment", [1]), ("go to moment 2", [1]), ("show me the mistakes", [1]), ("what I did well", None), ("show me what I did well", [0]), ("just the good bits", [0]),
    ("take me through it again", [0, 1]), ("in slow motion", [0]), ("show me the breakdown", [0, 1])])
def test_said_while_it_is_up(up, said, which):
    up._just = False
    up.handle(said)
    assert (up.tour and up.tour.which) == which


def test_and_then_only_when_it_was_just_talked_about(up):
    up._just = False
    assert up.handle("next") is None and not up.answers("again")
    assert up.handle("moment one") and up.answers("again") and up.handle("next") and up.tour.which == [1]
    shown(up, Speaker())
    assert "last one" in up.handle("next") and up.handle("the fifth moment") == "There are only 2." and "didn't mark" in up.handle("show me the turning points")
    assert up.handle("that again in slow motion") and up.up.speed == "slow" and up.handle("normal speed") == "Back to full speed." and up.up.speed == "normal"
    assert up.handle("pause") == "Paused." and up.handle("play the clip") == "There." and up.loud() and up.handle("close it") == "Gone." and up.showing() is None and not up.loud()
    assert up.handle("next moment") is None


def test_the_same_clip_again(up):
    said = up.handle("break down my last clip")
    assert said.startswith("I've been through that one already.") and up.tour.which == [0, 1] and len(up.jobs) == 1
    up._go = lambda: None
    assert "I'll go through" in up.handle("break down my last clip again") and len(up.jobs) == 2


def test_a_clip_that_is_gone(up):
    os.unlink(up.jobs[0]["name"])
    assert "isn't there any more" in up.handle("show me the breakdown") and up.tour is None


def test_what_the_page_says(up, monkeypatch):
    key = up.up.key
    assert not up.from_page("other", "on", None) and not up.from_page(key, "dance", None) and not up.from_page(key, "pick", 5)
    assert up.from_page(key, "pick", 1) and up.up.at == 1 and "Moment 2 is up now" in up.stage.card["about"]
    up._tell_page(up.up, "moment", 0)
    assert up.from_page(key, "arrived", 0) and not up.up.arrived.is_set()
    up.from_page(key, "arrived", up.up.order)
    assert up.up.arrived.is_set()
    up.from_page(key, "failed", None)
    until(lambda: up.stage.card["order"]["do"] == "reload")
    assert up.file(key).read_bytes() == b"copy"


def test_a_game_stops_the_clip_and_the_music_keeps_its_pause(up):
    up._just = False
    assert up.handle("pause") is None and up.handle("faster") is None
    up.from_page(up.up.key, "on", None)
    assert up.loud()
    up.on_game("Halo")
    assert not up.loud() and up.stage.card["order"]["do"] == "pause"


def test_yes_brings_a_closed_card_back(up):
    up.stage.hide("card")
    assert up.handle("yes") and up.showing() is up.tour.up
    up._offered = True
    assert up.handle("yes, show me the mistakes") and up.tour.which == [1]


def test_one_copy_at_a_time_and_nobody_is_held_up_by_it(up):
    hold, copies = threading.Event(), []
    up.work = lambda args: (copies.append(args), hold.wait(5))
    for _ in range(3):
        up.from_page(up.up.key, "failed", None)
    until(lambda: copies)
    up.handle("take me through it")
    began = time.monotonic()
    assert up.show(up.tour, Speaker(), voiced=lambda: True) and time.monotonic() - began < 2 and len(copies) == 1
    hold.set()
    until(lambda: not up._copying)


def test_turning_back_to_an_earlier_one(up, tmp_path):
    first = up.up.key
    up.jobs.append({**up.jobs[0], "asked": "2020-01-01T00:00:00", "title": "Halo clip"})
    up._put_up(up.jobs[-1])
    up.stage.card = next(c for c in up.stage.cards if c["key"] == first)
    assert up.file(first) and up.from_page(first, "pick", 1) and up.up.key == first and up.handle("the first moment") and up.tour.up is up.up


# ---------- the video for the page ----------
def test_the_page_gets_the_clip_in_pieces(up):
    hud = Hud(CFG, port=0)
    hud.stage.replays = up
    base = hud.start()
    base = base.rstrip("/")

    def get(key, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"{base}/api/replay-video?key={key}&n=1", headers=headers), timeout=5) as r:
                return r.status, r.read(), r.headers.get("Content-Range"), r.headers["Content-Type"]
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, b"", None, None
    key = up.up.key
    try:
        assert get(key) == (200, b"0123456789", None, "video/mp4")
        assert get(key, Range="bytes=2-4") == (206, b"234", "bytes 2-4/10", "video/mp4") and get(key, Range="bytes=7-")[1] == b"789" and get(key, Range="bytes=-2")[1] == b"89"
        assert get(key, Range="bytes=20-")[0] == 416 and get("../../config.yaml")[0] == 404 and get(key, Host="evil.example")[0] == 403
        post = urllib.request.Request(f"{base}/api/replay", json.dumps({"key": key, "do": "pick", "n": 0}).encode(), {"Content-Type": "application/json"})
        assert json.load(urllib.request.urlopen(post, timeout=5)) == {"ok": True} and up.up.at == 0
    finally:
        hud.stop()


# ---------- the video work itself ----------
@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """Eight seconds, still and quiet but for a flash and a bang at 5 s."""
    av = pytest.importorskip("av")
    import numpy as np

    path = tmp_path_factory.mktemp("film") / "Game 2026-12-25 10.00.00.mp4"
    with av.open(str(path), "w") as out:
        v = out.add_stream("libx264", rate=20)
        v.width, v.height, v.pix_fmt = 320, 180, "yuv420p"
        a = out.add_stream("aac", rate=48000, layout="mono")
        for i in range(160):
            picture = np.full((180, 320, 3), 40, np.uint8)
            picture[60:120, i * 2:i * 2 + 20] = 200
            if 100 <= i < 110:
                picture[:] = 250 if i % 2 else 5
            out.mux(v.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")))
        out.mux(v.encode())
        t = np.arange(48000 * 8) / 48000
        wave = np.sin(t * 2000) * np.where((t > 5) & (t < 5.5), 0.8, 0.01)
        for i in range(0, len(wave), 1024):
            f = av.AudioFrame.from_ndarray(wave[None, i:i + 1024].astype(np.float32), format="fltp", layout="mono")
            f.rate, f.pts = 48000, i
            out.mux(a.encode(f))
        out.mux(a.encode())
    return path


def test_the_program_finds_what_is_lively(film, tmp_path):
    look = replay_video.look(film, tmp_path)
    assert look["seconds"] == pytest.approx(8, abs=0.1) and look["from"] == 0 and look["plays"] and len(look["motion"]) == len(look["sound"]) == replay_video.BARS
    assert look["loud"] and look["loud"][0] == pytest.approx(5, abs=0.3) and 95 < look["motion"].index(max(look["motion"])) < 115
    assert look["sheets"] and all((tmp_path / s).is_file() for s in look["sheets"])


def test_frames_come_with_their_own_time(film, tmp_path):
    got = [(t, p.getpixel((round(t * 40) + 10, 90))[0]) for t, p in replay_video.frames(film, [7.5, 0.0, 2.02])]
    assert [t for t, _ in got] == [0.0, 2.05, 7.5] and all(v > 150 for _, v in got)
    near = replay_video.near(film, tmp_path, [0.1, 7.9], 8.0)
    assert near["sheets"] == ["near-1.jpg", "near-2.jpg"] and near["times"][0][0] == 0 and near["times"][1] == sorted(set(near["times"][1])) and near["times"][1][-1] <= 8


def test_only_the_end_of_a_long_one(film, monkeypatch):
    monkeypatch.setattr(replay_video, "LONGEST", 4)
    look = replay_video.liveliness(film)
    assert look["from"] == pytest.approx(4, abs=0.1) and min(replay_video.which(look)) >= look["from"]


def test_it_runs_as_a_program(film, tmp_path):
    it = Replays(None, folder=tmp_path)
    assert it._program(["look", str(film), str(tmp_path)])["plays"]
    it._program(["copy", str(film), str(tmp_path / "copy.mp4")])
    assert replay_video.plays(tmp_path / "copy.mp4")
    with pytest.raises(ValueError):
        it._program(["look", str(__file__), str(tmp_path)])


# ---------- in the whole of him ----------
@pytest.fixture
def whole(tmp_path, monkeypatch):
    from together import everything

    brain, _ = everything(tmp_path, monkeypatch)
    it, *_ = make(tmp_path / "clips")
    clip(tmp_path / "clips" / "Videos")
    done(it)
    it.stage.window, brain.replays, brain.stage, it._offered = lambda *a: True, it, it.stage, False
    return brain, it


def test_a_yes_goes_to_what_was_asked_last(whole):
    brain, it = whole
    brain.history.append(("(news)", f"I've been through your Rocket League clip, sir. {OFFER}"))
    it._offered = True
    reply = brain.instant("yes")
    assert reply.details["local"] == "replay" and it.tour.which == [0, 1] and brain.history.last() == reply.text
    it._offered = True
    brain.history.append(("add milk to my list", "Added. Anything else?"))
    assert brain._about_replays("yes") is None


def test_said_while_the_card_is_up_or_not(whole):
    brain, it = whole
    assert brain.instant("show me the mistakes").details["local"] == "replay" and it.tour.which == [1] and brain.for_heads_up("next moment")
    it.stage.hide("card")
    assert brain._about_replays("show me the mistakes") is None and not brain.for_heads_up("next moment")


def test_main_shows_it_only_where_there_is_someone_to_see(whole):
    from jarvis import main

    brain, it = whole
    it.handle("the first moment")
    shows, brain.gaming = [], None
    it.show = lambda tour, speaker, voiced, stopped: shows.append((tour.which, speaker.scene, voiced()))
    bus, speaker = types.SimpleNamespace(watched=lambda: True, muted={"voice": False}), types.SimpleNamespace(scene=False)
    assert main._show_replay(brain, it.tour, speaker, bus) and shows == [([0], True, True)] and not speaker.scene
    bus.watched = lambda: False
    assert not main._show_replay(brain, it.tour, speaker, bus)
    bus.watched, it.far = lambda: True, lambda: True
    assert not main._show_replay(brain, it.tour, speaker, bus) and len(shows) == 1
