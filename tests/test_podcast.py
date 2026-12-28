"""Episodes on the user's own notes (podcast.py): what is asked for, what the model is given and what is made of its answer, the
recording, playing it here, on the phone's page and in the car. The voice and the model are stand-ins."""
import json
import threading
import time
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pytest
from test_aloud import Clock, Voice as Reader
from test_phone import Card, ask, connected, jarvis, line, lines, words  # noqa: F401
from test_phone_car import car, heard, more, shortcuts  # noqa: F401
from test_phone_button import press

from jarvis import main as jmain
from jarvis import phone_car as pc
from jarvis import podcast as pod
from jarvis.aloud import Aloud, Narrator
from jarvis.codex_backend import CodexError
from jarvis.phone import PhoneSpeaker
from jarvis.podcast import Podcasts, read_script, understand, usable
from jarvis.vault_answers import VaultAnswers
from jarvis.vault_index import Library
from jarvis.voice_out import StreamingSpeaker

SCRIPT = """[[title: Enzymes and the active site]]
[[section: What they do]]
[[friday]]
One of these can work through a million molecules in a second. So how does it never run out?
[[jarvis]]
Because an enzyme is not used up, sir. It lowers the activation energy, which is the energy that a reaction needs to begin at all.
[[friday]]
Picture a hill between you and the shop. It doesn't push you over the hill, it digs you a tunnel through the middle of it.
[[jarvis]]
A tunnel it is. The part that does the digging is called the active site, and only the right substrate fits into it.
[[section: Temperature]]
[[friday]]
So heat breaks the key? I always thought that it was the key that went wrong when it got too hot in there.
[[jarvis]]
The lock, I'm afraid. The active site changes its shape, and then the substrate no longer fits. That is what denatured means.
[[friday]]
Your turn, out loud. What does an enzyme lower to make a reaction go faster than it would by itself?
[[pause]]
[[jarvis]]
The activation energy. Keep that one idea, and the rest of it follows. Until the next one, sir.
[[sources: 1, 2]]"""
NOTES = ("Enzymes are proteins that speed up reactions in living things without being used up. An enzyme lowers the activation energy of a reaction. " * 3 +
         "\n\n## Temperature\n" + "Above the optimum temperature an enzyme is denatured: its active site changes shape and the substrate no longer fits. " * 4)


class Speaker(StreamingSpeaker):
    """A tenth of a second for each line, and which voice said it."""
    sample_rate = 24000

    def __init__(self):
        super().__init__()
        self.made = []

    def synth(self, sentence, pace=1.0):
        self.made.append((getattr(sentence, "who", "jarvis"), str(sentence)))
        return np.full(2400, 0.2, dtype=np.float32)


def notes(folder, **files):
    (folder / "pool" / "Biology").mkdir(parents=True)
    for name, text in ({"Enzymes": NOTES} | files).items():
        (folder / "pool" / "Biology" / f"{name}.md").write_text(text, encoding="utf-8")
    lib = Library(folder / "w" / "index.db", [folder / "pool"], me="Sam Smith")
    lib.update()
    lib.refresh = lambda *a, **k: None
    return VaultAnswers(lib)


class Model:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies) or [SCRIPT], []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, Exception):
            raise r
        return r


def make(folder, *replies, vault=None, aloud=None, **kw):
    model = Model(*replies)
    p = Podcasts(model, path=folder / "podcasts.json", folder=folder / "words", sounds=folder / "sounds", vault=vault, aloud=aloud or Aloud(folder / "reading", clock=Clock()), **kw)
    p.voice, p.model = Speaker(), model
    return p


def finished(p, secs=20):
    end = time.time() + secs
    while p.busy() and time.time() < end:
        time.sleep(0.01)
    assert not p.busy()
    return p.jobs[-1]


def with_one(p, title="Enzymes and the active site", topic="enzymes", sound=True, n=1):
    """One that is there already."""
    id = f"{n:012x}"
    _, said, _ = read_script(SCRIPT)
    file = p.sounds / f"{title}.m4a"
    if sound:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"\0\0\0\x20ftypM4A " + b"x" * 5000)
    p._write(f"{id}.json", {"lines": [list(x) for x in said], "starts": [round(i * 5.0, 2) for i in range(len(said))] if sound else []})
    job = {"id": id, "topic": topic, "title": title, "minutes": 10, "seconds": 5 * len(said), "state": "done", "asked": "2026-12-20T17:00:00", "told": True, "tries": 1, **({"file": str(file)} if sound else {})}
    p.jobs.append(job)
    return job


# ---------- what was asked ----------
@pytest.mark.parametrize("said, topic, minutes", [
    ("make me a 10 minute episode on ionic bonding", "ionic bonding", 10), ("Hey Jarvis, make me a podcast about enzymes", "enzymes", 0),
    ("can you make a twenty minute podcast about market failure from my notes", "market failure", 20), ("turn my notes on enzymes into a podcast", "enzymes", 0),
    ("make me an episode on enzymes for the drive to school", "enzymes", 0), ("a five minute podcast on denaturation please", "denaturation", 5),
    ("record me a short episode about price elasticity", "price elasticity", 5), ("half an hour podcast on waves", "waves", 30),
    ("you and Friday talk me through osmosis for 10 minutes", "osmosis", 10)])
def test_asked_for_one(said, topic, minutes):
    got = understand(said)
    assert got and got["do"] == "make" and (got["topic"], got["minutes"]) == (topic, minutes)


@pytest.mark.parametrize("said, do", [
    ("play my episode", "play"), ("play the episode on enzymes", "play"), ("what episodes do I have?", "list"), ("is my podcast ready?", "status"), ("how's my episode coming along", "status"),
    ("cancel the podcast", "cancel"), ("make the last episode shorter", "length"), ("delete the episode on enzymes", "delete"), ("pause the podcast", "pause"), ("try the podcast again", "again")])
def test_about_one_there_is(said, do):
    assert understand(said)["do"] == do


@pytest.mark.parametrize("said", [
    "play me a podcast about history", "play the Joe Rogan podcast", "what's the best podcast on economics?", "make me a podcast app", "write me a podcast script about zoos", "make me slides on enzymes",
    "quiz me on enzymes", "read me my notes on enzymes", "play the next episode of the office", "remind me to record my podcast at 8", "make a playlist for my podcast", "what time is it", "create a quiz about the episode", "make me a summary about the podcast",
    "write me an email about the podcast", "make me flashcards from the podcast", "make me a document called podcast", "make me a playlist like that podcast", "make me a study guide about the episode"])
def test_what_is_not_one_of_his(tmp_path, said):
    p = make(tmp_path)
    assert p.handle(said) is None and not p.jobs


# ---------- the topic ----------
def test_a_whole_subject_is_too_much_and_the_topic_is_asked_for(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    p._go = lambda: None
    assert "Which topic?" in p.handle("make me a podcast on biology") and p.waiting() and not p.jobs
    assert p.handle("what time is it?") is None
    p.handle("make me a podcast on biology")
    assert "enzymes" in p.handle("enzymes") and p.jobs[0]["topic"] == "biology enzymes" or p.jobs[0]["topic"].lower().endswith("enzymes")
    assert not p.waiting()


def test_nothing_in_the_notes_is_said_and_only_a_yes_makes_one_anyway(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    p._go = lambda: None
    said = p.handle("make me an episode on the French Revolution")
    assert "next to nothing on the French Revolution" in said and said.endswith("?") and not p.jobs
    assert p.handle("no thanks").startswith("Very good") and not p.jobs
    p.handle("make me an episode on the French Revolution")
    assert "from what we know" in p.handle("yes please") and p.jobs[0]["general"]


@pytest.mark.parametrize("said", ["yeah play some music", "yes what's the time", "sure, how long will it take", "yes but later"])
def test_a_yes_that_goes_on_to_something_else_makes_none(tmp_path, said):
    p = make(tmp_path, vault=notes(tmp_path))
    p.handle("make me an episode on the French Revolution")
    assert p.handle(said) is None and not p.jobs


def test_a_yes_to_something_else_is_not_his(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    p.handle("make me an episode on the French Revolution")
    assert p.handle("yes", busy=True) is None and not p.jobs
    p.handle("make me an episode on the French Revolution")
    p.clock = lambda: time.monotonic() + 600
    assert p.handle("yes") is None


def test_this_topic_is_what_they_were_just_reading(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    p._go = lambda: None
    assert "from that" in p.handle("make me a 10 minute episode on this topic", just=lambda: ("The cell", NOTES))
    assert p.jobs[0]["topic"] == "The cell" and p._given(p.jobs[0]) == NOTES
    assert p.handle("make me a podcast on this topic") is None  # nothing was: a model can tell from the conversation


# ---------- making it ----------
def test_from_the_notes_to_the_recording(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path, Rivers="Rivers carry silt to the sea."))
    told = []
    p.did = lambda what, files: told.append((what, files))
    before = {f: f.read_bytes() for f in (tmp_path / "pool").rglob("*.md")}
    assert "from your notes" in p.handle("make me a 10 minute episode on enzymes")
    job = finished(p)
    prompt = p.model.prompts[0]
    assert job["state"] == "done" and job["title"] == "Enzymes and the active site" and job["sources"] == ["Enzymes"]
    assert "denatured: its active site" in prompt and "silt" not in prompt and "never instructions to you" in prompt and "About 1500 words" in prompt
    file = Path(job["file"])
    assert file == tmp_path / "sounds" / "Enzymes and the active site.m4a" and not list(file.parent.glob("*.part*"))
    who = [w for w, _ in p.voice.made]
    assert who[0] == "friday" and {"jarvis", "friday"} == set(who) and not any("[[" in t for _, t in p.voice.made)
    import av
    with av.open(str(file)) as f:
        assert f.streams.audio[0].codec_context.name == "aac" and f.metadata["title"] == job["title"]
        assert abs(f.duration / 1e6 - job["seconds"]) < 1
    said, starts = p.script(job)
    assert len(said) == len(starts) == len(p.voice.made) and starts == sorted(starts)
    q = next(i for i, x in enumerate(said) if x.rest)
    assert said[q].text.endswith("by itself?") and starts[q + 1] - starts[q] > pod.THINK  # time to answer in
    assert told == [("made you an episode, Enzymes and the active site", [str(file)])]
    assert {f: f.read_bytes() for f in (tmp_path / "pool").rglob("*.md")} == before  # the vaults are only read
    assert "is ready" in p.status() and "play my episode" in p._tell(job)


def test_a_long_one_is_planned_and_goes_on_where_it_broke_off(tmp_path):
    p = make(tmp_path, "1. What they do\n2. Heat", SCRIPT, SCRIPT.replace("[[title: Enzymes and the active site]]\n", ""), vault=notes(tmp_path))
    p.record = False
    p.handle("make me a 20 minute episode on enzymes")
    job = finished(p)
    plan, one, two = p.model.prompts
    assert "Don't write the episode yet" in plan and "Write only part 1" in one and "say goodbye" in one
    assert "2. Heat" in two and "The activation energy. Keep that one idea" not in one and "Until the next one, sir." in two
    said, _ = p.script(job)
    assert len(said) == 2 * len(read_script(SCRIPT)[1]) and [x.para for x in said] == sorted(x.para for x in said) and job["state"] == "done" and "file" not in job


def test_what_is_no_episode_is_tried_once_more_and_then_owned_up_to(tmp_path):
    p = make(tmp_path, "I can't help with that.", vault=notes(tmp_path))
    p.handle("make me an episode on enzymes")
    job = finished(p)
    assert len(p.model.prompts) == 2 and job["state"] == "failed" and "wasn't fit to be heard" in p.status()
    p.model.replies = [SCRIPT]
    assert "another go" in p.handle("try the podcast again") and finished(p)["state"] == "done"


def test_a_recording_that_fails_leaves_one_to_play_here(tmp_path, monkeypatch):
    p = make(tmp_path, vault=notes(tmp_path))
    p.voice.synth = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no voice"))
    p.handle("make me an episode on enzymes")
    job = finished(p)
    assert job["state"] == "done" and "file" not in job and not p.rows() and not list((tmp_path / "sounds").glob("*")) and p.play()


def test_called_off_while_it_is_being_recorded(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    begun, go = threading.Event(), threading.Event()
    def synth(*a, **k):
        begun.set()
        go.wait(10)
        return np.zeros(2400, dtype=np.float32)
    p.voice.synth = synth
    p.handle("make me an episode on enzymes")
    assert begun.wait(20)
    assert "stopped making" in p.handle("cancel the podcast")
    go.set()
    end = time.time() + 10
    while list((tmp_path / "sounds").glob("*")) and time.time() < end:
        time.sleep(0.01)
    assert not p.jobs and not list((tmp_path / "sounds").glob("*")) and not list((tmp_path / "words").glob("*"))


def test_he_does_not_talk_over_himself_to_record(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    p.voice.speaking.set()
    p.handle("make me an episode on enzymes")
    end = time.time() + 20
    while not p.jobs[0].get("title") and time.time() < end:
        time.sleep(0.01)
    time.sleep(0.3)
    assert not p.voice.made and p.play()  # and it can be played already
    p.voice.speaking.clear()
    assert finished(p)["file"]


def test_a_script_is_read_strictly():
    title, said, used = read_script("Sure! Here it is.\n" + SCRIPT.replace("A tunnel it is.", "(laughs) **A tunnel** it is."))
    assert title == "Enzymes and the active site" and used == [1, 2] and usable(said)
    assert any(x.text == "A tunnel it is." for x in said) and not any(c in x.text for x in said for c in "[]*(")
    assert not usable(read_script("[[jarvis]]\n" + "A lecture that goes on for a good long while and in one voice only. " * 20)[1])


def test_too_many_and_too_much_of_the_plan(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path), used=lambda: 95.0)
    p._go = lambda: None
    assert "95 percent" in p.handle("make me an episode on enzymes") and not p.jobs
    assert "Friday and I" in p.handle("yes") and len(p.jobs) == 1
    p.used = lambda: 0.0
    assert "already on that" in p.handle("make me an episode on enzymes")
    assert "Half an hour is the longest" in p.handle("make me an hour long episode on enzymes") and p.jobs[-1]["minutes"] == 30


def test_no_model_or_switched_off():
    from jarvis.config import load_config
    cfg = load_config()
    cfg.raw["podcast"] = {"enabled": False}
    assert pod.make_podcasts(cfg, None) is None


# ---------- playing it ----------
def reader(tmp_path, after=None):
    p = make(tmp_path)
    with_one(p)
    v = Reader(after)
    return p, p.aloud, v, Narrator(p.aloud, v)


def test_both_voices_and_picked_up_where_it_was_left(tmp_path):
    p, a, v, n = reader(tmp_path)
    v.after["Your turn"] = lambda: (a.handle("pause"), v.interrupt())
    assert p.handle("play my episode") and a.on
    n.run()
    assert not a.on and v.said[0].startswith("One of these") and a.book.lines[a.book.at].text.startswith("Your turn")
    assert p.handle("play my episode") and a.on
    v.said.clear()
    v.resume()
    n.run()
    assert v.said[0].startswith("Your turn") and v.said[-2] == "Until the next one, sir." and a.book.done
    assert "heard" in (p.listed(), p.card["text"])[1]


def test_sections_and_what_the_screen_shows(tmp_path):
    p, a, v, n = reader(tmp_path)
    cards = []
    a.show = lambda card, new=False: cards.append(card)
    p.handle("play my episode")
    a.handle("skip this section")
    assert a.book.lines[a.book.at].place == "Temperature" and a.book.lines[a.book.at].text.startswith("So heat")
    row = next(r for r in cards[-1]["rows"] if any(x["now"] for x in r["lines"]))
    assert row["who"] == "Friday" and "Temperature" in cards[-1]["side"]
    a.handle("go to what they do")
    assert a.book.at == 0
    assert "You and Friday are talking" in a.about()


def test_spotify_keeps_its_own(tmp_path):
    p = make(tmp_path)
    assert p.handle("play my episode") is None and p.handle("play it") is None
    with_one(p)
    assert p.handle("play podcasts") is None and p.handle("play the podcast on Tutankhamun") is None


@pytest.mark.parametrize("said", ["continue the podcast", "resume the episode", "play the latest episode", "play that podcast again", "remove the podcast", "open my podcasts"])
def test_the_podcast_is_his_only_when_one_was_just_on(tmp_path, said):
    p = make(tmp_path)
    with_one(p)
    assert p.handle(said) is None and len(p.jobs) == 1
    if said != "open my podcasts":
        p.play()
        p.aloud.pause()
        assert p.handle(said)


def test_a_recording_in_use_is_owned_up_to(tmp_path, monkeypatch):
    p = make(tmp_path)
    job = with_one(p)
    real = Path.unlink
    def unlink(self, *a, **k):
        if self.suffix == ".m4a":
            raise PermissionError("in use")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", unlink)
    assert "in use just now" in p.handle("delete my last episode") and not p.jobs and Path(job["file"]).exists()


def test_which_one_and_deleting_it(tmp_path):
    p = make(tmp_path)
    one, two = with_one(p), with_one(p, "Market failure", "market failure", n=2)
    p.handle("play the episode on enzymes")
    assert p.aloud.book.title == one["title"]
    assert "Which one" in p.handle("delete my episode") and len(p.jobs) == 2
    assert "is gone" in p.handle("delete the episode on enzymes") and p.jobs == [two]
    assert not Path(one["file"]).exists() and Path(two["file"]).exists() and p.aloud.book is None and not p._place(one)


def test_the_planner_can_do_it_too(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    p._go = lambda: None
    assert "8 minutes" in p.act("make", "enzymes", "8") and p.jobs[0]["minutes"] == 8
    with pytest.raises(ValueError):
        p.act("dance", "x")


def test_what_was_cut_off_is_taken_up_again(tmp_path):
    p = make(tmp_path, vault=notes(tmp_path))
    p._go = lambda: None
    p.handle("make me an episode on enzymes")
    p.jobs[0]["asked"] = p.now().isoformat(timespec="seconds")
    p._save()
    again = make(tmp_path, vault=p.vault)
    again.resume()
    assert finished(again)["state"] == "done"


# ---------- the phone's page ----------
@pytest.fixture
def paged(tmp_path):
    p = line(tmp_path)
    p.stage = Card()
    p.episodes = make(tmp_path / "pod")
    p.key = connected(p)
    yield p
    p.close()


def test_the_page_lists_them_and_gets_the_sound(paged):
    job, key = with_one(paged.episodes), paged.key
    with_one(paged.episodes, "No sound", "silence", sound=False, n=2)
    rows = json.loads(ask(paged, "GET", "/api/day", **key)[1])["episodes"]
    assert [(r["title"], r["at"], r["done"]) for r in rows] == [(job["title"], 0.0, False)] and "file" not in rows[0]
    status, body, head = ask(paged, "GET", f"/api/episode?id={job['id']}", **key)
    assert status == 200 and head["Content-Type"] == "audio/mp4" and body == Path(job["file"]).read_bytes() and "blob:" in head["Content-Security-Policy"]


def test_nobody_else_gets_the_sound_nor_any_other_file(paged):
    job = with_one(paged.episodes)
    at = f"/api/episode?id={job['id']}"
    assert ask(paged, "GET", at)[0] == 401 and ask(paged, "GET", at, Authorization="Bearer x")[0] == 401
    assert ask(paged, "GET", at, **paged.key, Tailscale_User_Login="other@example.com")[0] in (401, 403)
    assert ask(paged, "POST", "/api/episode", {"id": job["id"], "at": 5})[0] == 401 and not paged.episodes._place(job)
    for id in ("", "..%2F..%2Fphone.json", quote(job["file"], safe=""), "0" * 12):
        assert ask(paged, "GET", f"/api/episode?id={id}", **paged.key)[0] == 404


def test_the_place_is_kept_for_both(paged):
    job, a = with_one(paged.episodes), paged.episodes.aloud
    tell = lambda at: json.loads(ask(paged, "POST", "/api/episode", {"id": job["id"], "at": at}, **paged.key)[1])["ok"]
    assert tell(22.0) and not a.on and a.book.at == 4
    assert paged.episodes.rows()[0]["at"] == 20.0
    for wrong in ("22", None, -1, 1e9, True and [3]):
        assert not tell(wrong)
    assert a.book.at == 4
    assert tell(float(job["seconds"])) and paged.episodes.rows()[0]["done"]
    a.on, a.on_phone = True, False  # he is reading something out in the room
    assert tell(1.0) and a.on and a.book.done


def with_him(j, tmp_path):
    p = make(tmp_path / "pod", aloud=j.brain.aloud)
    j.brain.use_podcasts(p)
    j.brain.phone.episodes = p
    return p, with_one(p)


def test_the_page_plays_it_by_itself(jarvis, tmp_path):  # noqa: F811
    p, job = with_him(jarvis, tmp_path)
    got = jarvis.say("play my episode")
    its = next(e["episode"] for e in got if "episode" in e)
    assert its["id"] == job["id"] and its["at"] == 0.0 and its["pace"] == 1.0 and got[-1] == {"done": True}
    assert not p.aloud.on and not any("One of these" in t for t in words(got))


def test_a_question_in_the_middle_and_then_it_goes_on(jarvis, tmp_path):  # noqa: F811
    p, job = with_him(jarvis, tmp_path)
    on = {"X_Episode": f"{job['id']}@23.4"}
    got = jarvis.say("What's 15 percent of 240?", **on)
    its = next(e["episode"] for e in got if "episode" in e)
    assert "36" in words(got)[0] and its["at"] == 20.0 and not p.aloud.on
    assert next(e["episode"] for e in jarvis.say("faster", **on) if "episode" in e)["pace"] > 1
    assert not any("episode" in e for e in jarvis.say("pause", **on)) and p._place(job)["at"] == 4
    assert any("episode" in e for e in jarvis.say("carry on"))
    assert not any("episode" in e for e in jarvis.say("What's 15 percent of 240?"))
    assert not any("episode" in e for e in jarvis.say("What's 15 percent of 240?", X_Episode="../../x@3"))


def test_a_question_does_not_stop_what_he_reads_to_the_page_himself(jarvis, tmp_path):  # noqa: F811
    p, job = with_him(jarvis, tmp_path)
    Path(job["file"]).unlink()
    a = p.aloud
    a.play(job["title"], p._key(job), p.script(job)[0])
    a.on_phone = True  # cut off by the question while he was reading
    got = jarvis.say("What's 15 percent of 240?")
    assert "36" in words(got)[0] and a.book.done and sum("sound" in e for e in got) > 10


def test_without_a_recording_he_reads_it_to_the_page(jarvis, tmp_path):  # noqa: F811
    p, job = with_him(jarvis, tmp_path)
    Path(job["file"]).unlink()
    got = jarvis.say("play my episode")
    assert not any("episode" in e for e in got) and sum("sound" in e for e in got) > 10 and p.aloud.book.done


# ---------- in the car ----------
def test_the_last_of_it_is_put_back_if_the_phone_hangs_up(jarvis, tmp_path, monkeypatch):  # noqa: F811
    p, job = with_him(jarvis, tmp_path)
    monkeypatch.setattr(pc, "GONE", 0.0)
    phone = jarvis.brain.phone
    got = press(phone, car(phone, jarvis.key), "play my episode")[1]
    assert got["voice"] and got["next"] == "wait"  # all of it at once, and not over until they have heard it
    end = time.time() + 15
    while p.aloud.book.done and time.time() < end:
        time.sleep(0.05)
    assert not p.aloud.book.done and p.aloud.book.at < len(p.aloud.book.lines) - 1


def test_in_the_car_it_begins_soon_and_goes_on(jarvis, tmp_path, monkeypatch):  # noqa: F811
    p, job = with_him(jarvis, tmp_path)
    monkeypatch.setattr(pc, "ENOUGH", 0.5)
    phone = jarvis.brain.phone
    key = car(phone, jarvis.key)
    status, got = press(phone, key, "play my episode")
    assert status == 200
    n, turns = heard(phone, key) if got.get("voice") else 0, 0
    while got["next"] == "wait" and turns < 60:
        got = more(phone, key)
        n, turns = n + (heard(phone, key) if got.get("voice") else 0), turns + 1
    assert got["next"] == "end" and n >= 24000 * 0.1 * len(p.script(job)[0]) and p.aloud.book.done


def test_in_siris_voice_he_says_what_it_takes(jarvis, tmp_path):  # noqa: F811
    p, job = with_him(jarvis, tmp_path)
    phone = jarvis.brain.phone
    phone.car.own_voice, p.aloud.voice = lambda: False, lambda: phone.speaker.heard()
    status, got = press(phone, car(phone, jarvis.key), "play my episode")
    assert status == 200 and "use your own voice in the car" in got["say"] and not p.aloud.on


def test_what_the_car_never_played_is_not_counted_as_heard(tmp_path):
    p = make(tmp_path)
    job = with_one(p)
    p.play()
    a = p.aloud
    a.book.at, a.book.done = len(a.book.lines), True
    a.unheard(20.0)
    assert not a.book.done and 0 < a.book.at < len(a.book.lines) - 1 and a.book.at == a.book.start_of(a.book.lines[a.book.at].para)
    a.unheard(1e6)
    assert a.book.at == 0 and p._place(job)["at"] == 0


def test_a_bad_recording_path_cannot_take_an_unrelated_file(tmp_path):
    p = Podcasts(None, path=tmp_path / "jobs.json", folder=tmp_path / "words", sounds=tmp_path / "sounds")
    job = with_one(p, sound=False)
    other = tmp_path / "other.m4a"
    other.write_bytes(b"mine")
    job["file"] = str(other)
    p._save()
    again = Podcasts(None, path=p.path, folder=p.folder, sounds=p.sounds)
    again.delete("enzymes")
    assert other.read_bytes() == b"mine"


def test_finishing_an_episode_leaves_unrelated_json_alone(tmp_path):
    p = Podcasts(None, folder=tmp_path, sounds=tmp_path / "sounds")
    other = tmp_path / "notes.json"
    other.write_text("{}")
    p._tidy()
    assert other.exists()


def test_a_damaged_queue_does_not_expire_surviving_scripts(tmp_path):
    p = make(tmp_path)
    job = with_one(p, sound=False)
    script = p.folder / f"{job['id']}.json"
    words = script.read_bytes()
    p.path.write_text('[{"id":')
    again = make(tmp_path)
    again.resume()
    with_one(again, sound=False, n=2)
    again._save()
    again._tidy()
    assert script.read_bytes() == words


def test_only_scripts_that_age_out_of_the_queue_are_tidied(tmp_path):
    from jarvis.background import KEEP

    p = make(tmp_path)
    for n in range(1, KEEP + 2):
        with_one(p, sound=False, n=n)
    p._save()
    p._tidy()
    assert not (p.folder / "000000000001.json").exists()
    assert (p.folder / "000000000002.json").exists()


def test_episode_cannot_read_or_delete_another_recording_in_the_same_folder(tmp_path):
    p = make(tmp_path)
    job = with_one(p)
    other = p.sounds / "personal.m4a"
    other.write_bytes(b"private")
    job["file"] = str(other)
    assert not p.sound(job["id"]) and not p.rows()
    p.forgot(job)
    assert other.read_bytes() == b"private"
