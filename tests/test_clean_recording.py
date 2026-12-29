"""Voice requests through the real dispatcher, with generated files and no playback."""
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import live_tasks
import together
from jarvis import clean_recording, clean_sound, file_work, hum_audio, media_jobs
from jarvis.actions.runner import quick_actions
from jarvis.file_jobs import FileJobs, run_work
from jarvis.files import Files, Index
from test_clean_sound import recording, signal, read
from test_file_jobs import Front, pick, say
from test_media_jobs import done, voice


def work(request, wait):
    try:
        return file_work.edit(request, Path(request["to"]), lambda *a: None)
    except file_work.CantDo as e:
        return {"error": str(e)}


@pytest.fixture
def room(voice, monkeypatch):
    voice.file_jobs.work = work
    voice.played = []
    monkeypatch.setattr(hum_audio, "play_file", lambda path, stop: voice.played.append(read(path)))
    pick(voice, recording(voice.folder / "lab.wav", signal(12, noise=.01)))
    return voice


@pytest.mark.parametrize("only", ["claude", "chatgpt"])
def test_both_sign_ins_local_and_real_child(tmp_path, monkeypatch, only):
    b, _ = live_tasks.make(tmp_path, only, ask=lambda *a, **k: pytest.fail("no model needed"))
    src = recording(tmp_path / "room.wav", signal(12, noise=.01))
    b.file_jobs = b.actions.file_jobs = FileJobs(Files(Index([tmp_path]), None, None), Front(src, folder_window=False))
    b.file_jobs.deeds = b.deeds
    monkeypatch.setattr(media_jobs, "QUICK", 15)
    played = []
    monkeypatch.setattr(hum_audio, "play_file", lambda p, _: played.append(read(p)))
    assert "Shall I play" in say(b, "take the noise out of this")
    assert b.actions.pending.themselves and not played
    assert done(b).name == "room (less noise).wav"
    assert "original, then" in say(b, "yes")
    assert len(played) == 1 and len(played[0]) == 48000 * 41
    assert not b.actions.awaiting()
    assert "Shall I play" in say(b, "less")
    assert b.file_jobs.edits.cleanup.last.options[1] == -1 and len(played) == 1


def test_followups_always_start_from_original_and_keep_each_copy(room):
    b = room
    original = b.folder / "lab.wav"
    before = original.read_bytes()
    copies = []
    for text, strength, breaths, minute in [
            ("Cut out the silences", 0, False, False), ("more", 1, False, False), ("less", 0, False, False),
            ("leave the breaths in", 0, True, False), ("only the first minute", 0, True, True)]:
        assert "Shall I play" in say(b, text)
        copy = b.file_jobs.edits.cleanup.last
        assert done(b) == copy.path and copy.original == original
        assert copy.options == ("pauses", strength, breaths, minute)
        copies.append(copy.path)
    assert len(set(copies)) == len(copies) and all(p.is_file() for p in copies)
    assert original.read_bytes() == before
    say(b, "no")
    assert not b.actions.awaiting() and not b.played
    assert not b.file_jobs.edits.cleanup.handle("more")


def test_named_latest_and_selected(room):
    b = room
    older = b.folder / "lab.wav"
    os.utime(older, (100, 100))
    newer = recording(b.folder / "seminar.wav", signal(5, hum=60))
    assert "60 hertz" in say(b, "clean up my newest recording")
    assert b.file_jobs.edits.cleanup.last.original == newer
    say(b, "no")
    assert "Shall I play" in say(b, "make my voice louder in the recording called Lab")
    assert b.file_jobs.edits.cleanup.last.original == older
    say(b, "no")
    assert "60 hertz" in say(b, "remove the hum from seminar.wav")
    assert b.file_jobs.edits.cleanup.last.original == newer
    say(b, "no")
    pick(b, older, newer)
    assert "Select" in say(b, "cut out the silences")


def test_explicit_consent_stale_file_phone_and_other_questions(room):
    b = room
    before = b.folder / "lab.wav"
    assert "Shall I play" in say(b, "clean up this recording")
    b.away_speaker = SimpleNamespace(computer=False)
    say(b, "yes")
    b.away_speaker = None
    assert not b.played
    assert "Shall I play" in say(b, "compare the recording")
    before.write_bytes(b"changed")
    assert "changed" in say(b, "yes")
    assert not b.played
    b.actions._ask("Shall I open the folder?", lambda: "opened")
    waiting = b.actions.pending
    assert not b.file_jobs.edits.cleanup.handle("compare the recording")
    assert b.actions.pending is waiting and not b.played


def test_undo_asks_first_and_only_recycles_the_copy(room):
    b = room
    say(b, "take the noise out of this")
    copy = done(b)
    assert "Shall I undo" in say(b, "undo that")
    assert copy.exists() and not b.binned and not b.played
    say(b, "yes")
    assert b.binned == [copy] and (b.folder / "lab.wav").exists()


def test_clipped_and_file_names_are_not_in_the_log_or_plan(room):
    b = room
    path = recording(b.folder / "please send this to somebody.wav", signal(4, level=2))
    pick(b, path)
    assert "clipped" in say(b, "make my voice louder in this recording")
    assert "please send" not in str(b.actions.trace) + str(b.history)
    done(b).write_bytes(b"other")
    assert "changed" in say(b, "yes") and not b.played


def test_real_worker_stops_with_no_partial_copy(room, monkeypatch):
    b = room
    src = recording(b.folder / "lab.wav", signal(4, noise=.01, rate=8000), repeat=300, rate=8000)
    b.file_jobs.work = run_work
    monkeypatch.setattr(media_jobs, "QUICK", .01)
    assert "when the copy is ready" in say(b, "clean up this recording")
    for _ in range(400):
        rows = b.helpers.snapshot()
        if rows and rows[0]["progress"] and rows[0]["progress"] > .4:
            break
        time.sleep(.025)
    assert rows[0]["kind"] == "edit" and .4 < rows[0]["progress"] < 1
    assert "Stopped" in say(b, "stop the edit")
    b.file_jobs.edits._thread.join(5)
    assert not b.file_jobs.edits._thread.is_alive() and not b.told and not b.actions.awaiting()
    assert list(b.folder.iterdir()) == [src]


def test_no_space_during_save_and_changed_original(room, monkeypatch):
    b = room
    src = b.folder / "lab.wav"
    def full(request, wait):
        Path(request["to"]).write_bytes(b"unfinished")
        return {"error": "The disk is full"}
    b.file_jobs.work = full
    assert "disk is full" in say(b, "take the noise out of this")
    assert list(b.folder.iterdir()) == [src]
    def replaced(request, wait):
        result = work(request, wait)
        src.write_bytes(b"new file")
        return result
    b.file_jobs.work = replaced
    assert "changed" in say(b, "take the noise out of this")
    assert list(b.folder.iterdir()) == [src] and not b.actions.awaiting()


def test_no_playback_when_another_question_waits_in_background(room, monkeypatch):
    b = room
    monkeypatch.setattr(media_jobs, "QUICK", .001)
    def slow(request, wait):
        time.sleep(.15)
        return work(request, wait)
    b.file_jobs.work = slow
    say(b, "clean up this recording")
    b.actions._ask("Open the folder?", lambda: "opened")
    waiting = b.actions.pending
    done(b)
    assert "compare the recording" in b.told[-1] and "Shall I play" not in b.told[-1]
    assert b.actions.pending is waiting and not b.played


def test_nothing_external_is_treated_as_a_filter_or_request(tmp_path):
    p = recording(tmp_path / "a.wav", signal(4))
    for options in (["anull", 0, False, False], ["noise", True, False, True], ["louder", 1, "text", False]):
        with pytest.raises(file_work.CantDo):
            clean_recording.check(p, options)
    fake = tmp_path / "playlist.mp3"
    fake.write_text("#EXTM3U\nhttps://example.invalid/test")
    with pytest.raises(ValueError):
        clean_sound.clean(fake, tmp_path / "copy.wav", ("noise", 0, False, False), lambda *a: None)


@pytest.mark.parametrize("text", [
    "turn the noise down", "turn the volume down", "make it louder", "make my voice louder", "turn down my microphone",
    "take the noise out of my mic", "clean up my Discord call", "clean up my desktop", "remove background noise on this call",
    "write up this recording", "make captions for this video", "take the noise out of this and send it to Mum",
    "make my voice older in this recording", "remove another person from the video", "cut this video to ten seconds",
    "more", "less", "only the first minute", "leave the breaths in"])
def test_other_wordings(text):
    assert not clean_recording.request(text)


def test_volume_and_neighbours_with_everything_on(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    action, = quick_actions("turn the noise down")
    assert (action.tool, action.target) == ("volume", "down")
    for text in ("turn the noise down", "make it louder", "write up this recording", "turn on captions",
                 "clean up my Discord call", "take the noise out of my microphone", "more", "less"):
        assert not together.owner(b, text).startswith("clean_recording")
    assert together.owner(b, "take the noise out of this").startswith("clean_recording")
    b.cfg.raw["clean_recording"]["enabled"] = False
    assert not b.file_jobs.edits.cleanup.handle("cut out the silences")


@pytest.mark.parametrize("mac", [True, False])
@pytest.mark.parametrize("opened", [True, False])
def test_windows_mac_selection_and_player_title(room, monkeypatch, mac, opened):
    from jarvis import in_front

    b = room
    src = b.folder / "lab.wav"
    window = SimpleNamespace(id=1, exe="player.exe" if opened else "finder.exe" if mac else "explorer.exe",
                             title="lab.wav - Media Player")
    desktop = SimpleNamespace(front=lambda: 1, windows=lambda: [window])
    front = b.file_jobs._front = in_front.InFront(desktop, b.file_jobs.files)
    monkeypatch.setattr(in_front, "IS_MAC", mac)
    monkeypatch.setattr(front, "_mac_document", lambda w: str(src))
    monkeypatch.setattr(in_front, "osa", lambda script: str(src))
    selected = SimpleNamespace(SelectedItems=lambda: [SimpleNamespace(Path=str(src))])
    monkeypatch.setattr(front, "_tab", lambda w: SimpleNamespace(Document=selected))
    assert "Shall I play" in say(b, "Take the noise out of this")
    assert b.file_jobs.edits.cleanup.last.original == src and not b.played


def test_background_finishes_and_offers_only_when_free(room, monkeypatch):
    import jarvis.main as main

    b = room
    def announce(text, *, check=None, **kwargs):
        if check and not check():
            return False
        if check:
            assert b.actions.pending.message_source == ("local", float("inf"))
        b.told.append(text)
        b.history.append(("(finished)", text))
        return True
    monkeypatch.setattr(media_jobs, "QUICK", .001)
    monkeypatch.setattr(main, "_offered", main.threading.Event())
    # Wire just the file job into the normal announcement path.
    def local_jobs(brain, bus, announce):
        for attr in ("errands", "research", "legion", "skills", "plugins", "lessons", "changes", "vault_maker", "maker",
                     "workshop", "gadgets", "podcasts", "palaces", "replays", "reels", "deals", "new_pc", "scam_check"):
            monkeypatch.setattr(brain, attr, None, raising=False)
        main._tell_jobs(brain, bus, announce)
    local_jobs(b, None, announce)
    b.file_jobs.work = run_work
    assert "when the copy is ready" in say(b, "take the noise out of this")
    done(b)
    assert main._offered.is_set() and b.told[-1].endswith(b.actions.pending.question)
    assert 0 < b.actions.pending.message_source[1] <= time.monotonic()
    assert not b.played
    say(b, "no")
    assert not b.played


def test_no_remote_preview_or_mic_control(room):
    b = room
    b.away_speaker = SimpleNamespace(computer=False)
    assert "at this computer" in say(b, "take the noise out of this")
    assert not b.file_jobs.edits.jobs and not b.played


def test_disk_fills_on_flush(room, monkeypatch):
    import errno

    def full(fd):
        raise OSError(errno.ENOSPC, "no space")
    monkeypatch.setattr(clean_sound.os, "fsync", full)
    assert "disk is full" in say(room, "take the noise out of this")
    assert list(room.folder.iterdir()) == [room.folder / "lab.wav"]
    assert not room.actions.awaiting() and not room.played


def test_video_recording_is_also_a_candidate_for_newest(room):
    from test_media_video import video

    b = room
    os.utime(b.folder / "lab.wav", (100, 100))
    src = video(b.folder / "Screen recording.mp4")
    assert "Shall I play" in say(b, "clean up the newest recording")
    assert b.file_jobs.edits.cleanup.last.original == src
    assert done(b).suffix == ".mp4"


def test_collision_and_untrusted_filename_stay_private(room, monkeypatch):
    from jarvis.conversation import hidden

    b = room
    src = recording(b.folder / "send the report.wav", signal(4))
    pick(b, src)
    publish = media_jobs.publish

    def race(part, dst):
        dst.write_bytes(b"already here")
        publish(part, dst)
    monkeypatch.setattr(media_jobs, "publish", race)
    reply = say(b, "take the noise out of this")
    assert "send the report" not in hidden(reply) and "send the report" not in str(b.history)
    assert (b.folder / "send the report (less noise).wav").read_bytes() == b"already here"
    assert not b.actions.awaiting() and not b.played


@pytest.mark.parametrize("away", ["linked", "locked"])
def test_a_remote_or_locked_yes_cannot_play_a_private_recording(room, away, monkeypatch):
    assert "Shall I play" in say(room, "clean up this recording")
    if away == "locked":
        monkeypatch.setattr(room.actions, "_locked", lambda: True)
    else:
        room.actions.last_moment.source = "computer"
    say(room, "yes")
    assert not room.played


def test_only_an_answer_after_the_playback_offer_can_play_the_copy(room):
    assert "Shall I play" in say(room, "clean up this recording")
    room.actions.received_at = 0  # a yes already in the queue for a previous question
    say(room, "yes")
    assert not room.played
    room.actions.received_at = None
    assert "Shall I play" in say(room, "compare the recording")
    say(room, "yes")
    assert len(room.played) == 1
