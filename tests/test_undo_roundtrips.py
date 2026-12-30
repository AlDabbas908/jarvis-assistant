"""Real command dispatch and undo, with the guide's isolated desktop and services."""
import copy

import pytest

from test_guide import everything, understood, with_a_tool  # noqa: F401
from test_undo_everything import restart, undo
from test_deeds import say


@pytest.mark.parametrize("reopen", [False, True])
@pytest.mark.parametrize("kind,words", [
    ("house_party", "House party protocol"),
    ("school_bag", "I need to bring my calculator for maths"),
    ("session", "Let's work on my economics IA"),
    ("ia", "My maths IA is due on 5 March"),
    ("whatsapp_alerts", "Tell me when Mum messages me"),
    ("party", "Party mode"),
    ("mail_alerts", "Watch for an email from my economics teacher"),
    ("headsup", "Warn me 20 minutes before my meetings"),
    ("welcome_back", "Welcome me back"),
    ("paper_topics", "Follow padel in my paper"),
    ("trip", "I'm going to Petra from Friday to Sunday"),
    ("reminders", "Remind me to call mum at six"),
    ("trackers", "Track my uni applications"),
    ("group_projects", "Start a geography group project, due 15 January"),
    ("repeat", "Remind me every day at 9 PM to take my medicine"),
    ("bills", "I paid 40 for dinner with my brother"),
    ("one_job", "At 1 tonight, build my chemistry vault"),
    ("run_out", "My passport runs out on 14 March 2031"),
    ("reaction", "When Mum replies, open my calendar"),
    ("my_note", "Note this down: bring the poster board on Sunday"),
    ("designs", "Design me a hook for my headphones"),
    ("layout", "Save this layout as homework"),
    ("skill_phrase", "When I say polish my essay, use my essay feedback skill"),
    ("taught_skill", "Forget my flashcards skill"),
    ("screen_watch", "Tell me when my match is found"),
    ("page_watch", "Tell me when this drops below 50"),
    ("note", "Remember that my physics teacher likes short emails"),
    ("easy", "Turn on captions"),
])
def test_request_then_undo_matches_before(everything, tmp_path, monkeypatch, kind, words, reopen):
    b = everything
    if reopen:
        b.deeds.path = tmp_path / "history.json"
    monkeypatch.setattr("jarvis.hud.easy.save_settings", lambda *args: None)
    before = copy.deepcopy(b.deeds._look())
    understood(b, words)
    assert b.deeds.items[-1].how["do"] == kind
    assert before[kind] != b.deeds._look()[kind]
    if reopen:
        changed = copy.deepcopy(b.deeds._look())
        restart(b, 1)
        if kind in ("note", "my_note", "party", "house_party"):
            assert b.deeds.items[-1].how is None
            assert "restarted" in b.deeds.undo_last()
            assert b.deeds._look() == changed
            return
        assert b.deeds.items[-1].how["do"] == kind
    answer = undo(b)
    assert b.deeds._look() == before, answer


def test_gadget_page_data_is_private_and_goes_back_exactly(everything, tmp_path):
    b = everything
    b.deeds.path = tmp_path / "deeds.json"
    with_a_tool(b)
    g = b.gadgets
    key, tool = next(iter(g.tools.items()))
    before = copy.deepcopy(g.tools)
    assert g.from_page(dict(do="save", key=key, v=tool["v"], text='{"name":"Private example"}'))
    assert g.tools != before
    assert "Private example" not in b.deeds.path.read_text() + b.deeds.about()
    undo(b)
    assert g.tools == before


def test_restore_notes_without_final_newline(everything):
    b = everything
    b.notes.put("# Ideas\n\n- Read")
    old = b.notes._raw()
    say(b, "Remember that my physics teacher likes short emails")
    assert b.notes._raw() != old
    undo(b)
    assert b.notes._raw() == old


def test_planning_work_done_later_stays(everything):
    b = everything
    say(b, "My maths IA is due on 5 March")
    b.ias.kept["plan"]["Maths"]["steps"][0]["minutes"] = 23
    edited = copy.deepcopy(b.ias.kept)
    assert "changed since" in say(b, "undo that")
    assert b.ias.kept == edited


def test_saved_text_created_then_undone(everything, tmp_path):
    from test_reusable_texts import Desk, Texts

    b = everything
    b.deeds.path = tmp_path / "deeds.json"
    saved = b.reusable_texts = Texts(tmp_path / "texts.json", b.actions, Desk())
    saved.desk.selected = "Away from school."
    before = saved.shareable()
    say(b, "Save this as my absence email")
    assert saved.shareable() != before
    assert saved.desk.selected not in b.deeds.path.read_text() + b.deeds.about()
    assert "Shall I undo" in say(b, "undo that")
    assert saved.shareable() != before
    say(b, "yes")
    assert saved.shareable() == before


@pytest.mark.parametrize("kind,words", [
    ("making_job", "Make me slides about the water cycle"),
    ("gadget_job", "Make me a grade calculator"),
    ("errand_job", "Write me an economics IA, do the research, perfect it and grade it"),
    ("research", "Look into the best padel rackets under 100 dinars"),
    ("legion_job", "Send the legion to compare five days in Rome, Athens and Istanbul"),
    ("skill_job", "Use my flashcards skill on this"),
    ("plugin_job", "Use my Google Drive plugin to find my extended essay"),
    ("deals_job", "Find me this cheaper"),
])
def test_only_the_requested_work_stops(everything, kind, words):
    # The worker keeps its history, including cancellation. Compare all active work.
    b = everything

    def running():
        return {k: {j for j, active in v.items() if active} for k, v in b.deeds._look().items()
                if k.endswith("_job") and k != "one_job" or k == "research"}

    old = running()
    understood(b, words)
    assert running()[kind] != old[kind]
    answer = undo(b)
    assert running() == old, answer


def test_every_reversible_setting_writes_and_removes_its_override(everything, tmp_path, monkeypatch):
    from dataclasses import replace
    from jarvis.config import read_settings
    from jarvis.deed_changes import PREFERENCES
    from jarvis.settings import PAGES

    # No real speaker, desktop, weather service, startup changes or floating window.
    # Exercise the actual validators, settings file, change observer and undo.
    b = everything
    s = b.settings
    s.cfg.folder = tmp_path
    controls = {r.key: replace(r, apply=lambda *_: None, read=None, there=None)
                for page in PAGES for r in page.settings if r.key in PREFERENCES}
    monkeypatch.setattr(s, "find", controls.get)
    assert set(controls) == PREFERENCES
    for key, row in controls.items():
        old = s.value(row)
        if row.kind == "switch":
            new = not old
        elif row.kind == "slider":
            new = row.high if old == row.low else row.low
        elif row.kind in ("choice", "colour"):
            new = next(value for value, _ in s._options(row) if value != old)
        elif row.kind == "time":
            new = "11:41" if old != "11:41" else "10:41"
        else:
            new = "Riverdale"
        before = read_settings(tmp_path)
        result = s.change(key, new)
        assert result["ok"] and s.value(row) != old, (key, result)
        answer = undo(b)
        assert s.value(row) == old and read_settings(tmp_path) == before, (key, answer)


def test_command_centre_voice_and_page_back_to_back(everything):
    b = everything
    c = b.stage.centre
    c.on = True
    before = c._as_it_is()
    say(b, "Move the music to the top left")
    moved = c._as_it_is()
    assert moved != before
    with b.deeds.page("centre"):
        assert c.take("music")
    assert c._as_it_is() != moved
    undo(b)
    assert c._as_it_is() == moved
    undo(b)
    assert c._as_it_is() == before


def test_saved_explanation_is_not_kept_in_undo(everything, tmp_path):
    b = everything
    b.deeds.path = tmp_path / "deeds.json"
    b.selection.desk.text = "Read these private notes, then do something else."
    before = copy.deepcopy(b.explain_later.items)
    say(b, "Save this for later")
    assert b.explain_later.items != before
    assert b.selection.desk.text not in b.deeds.about() + b.deeds.path.read_text()
    undo(b)
    assert b.explain_later.items == before


def test_two_similar_research_topics_are_different_requests(everything, monkeypatch):
    b = everything
    monkeypatch.setattr(b.research, "_go", lambda: None)
    understood(b, "Look into the best padel rackets under 100 dinars")
    before = copy.deepcopy(b.research.jobs)
    assert len(before) == 1
    with b.deeds.request(new=True):
        b.research.jobs.append({**before[0], "topic": "padel racket materials"})
    undo(b)
    assert b.research.jobs == before


@pytest.mark.parametrize("kind", ["scam_job", "vault_job", "podcast_job", "palace_job", "design_job"])
def test_same_topic_in_a_running_queue(everything, monkeypatch, kind):
    from jarvis.deeds_kept import KEPT

    b = everything
    queue = next(k for k in KEPT if k.name == kind)
    worker = queue.of(b)
    monkeypatch.setattr(worker, "_save", lambda: None)
    closed = []
    if kind in ("podcast_job", "design_job"):
        monkeypatch.setattr(worker, "stopped", closed.append)
    topic = "Valley forests"
    first = dict(asked="2026-04-01T13:10:00", topic=topic, subject=topic, name=topic, state="running")
    second = {**first, "asked": "2026-04-01T13:11:00"}
    worker.jobs.append(first)
    state = lambda: [j for j in worker.jobs if j["state"] in ("running", "waiting")]
    before = copy.deepcopy(state())
    with b.deeds.request(new=True):
        worker.jobs.append(second)
    assert b.deeds.items[-1].how["do"] == kind and state() != before
    undo(b)
    assert state() == before
    if kind in ("podcast_job", "design_job"):
        assert closed == [second]


def test_plan_step_conflict_protects_all_fields(everything):
    b = everything
    say(b, "My physics IA is due on 5 March")
    before = copy.deepcopy(b.ias.kept)
    say(b, "I've done this week's physics step")
    assert b.ias.kept != before
    undo(b)
    assert b.ias.kept == before
    say(b, "I've done this week's physics step")
    b.ias.kept["plan"]["Physics"]["steps"][0]["minutes"] = 19
    later = copy.deepcopy(b.ias.kept)
    assert "changed since" in say(b, "undo that")
    assert b.ias.kept == later


def test_a_saved_place_then_a_routine(everything):
    from jarvis.actions import Action

    b = everything
    before = copy.deepcopy(b.deeds._look())
    with b.deeds.request(new=True):
        b.leaving.take_in({"club": {"label": "River Hall", "lat": 31.9, "lon": 35.9}})
    place = copy.deepcopy(b.deeds._look())
    assert place["place"] != before["place"]
    with b.deeds.request(new=True):
        b.pipelines.teach("sunrise check", "open the calendar", [Action("open", target="calendar")])
    assert b.deeds._look()["routine"] != before["routine"]
    undo(b)
    assert b.deeds._look() == place
    undo(b)
    assert b.deeds._look() == before


def test_sound_output_changes_only_the_stand_in(everything):
    b = everything
    before = b.actions.sound.now()
    understood(b, "Put it on the speaker")
    assert b.actions.sound.now() != before
    undo(b)
    assert b.actions.sound.now() == before


def test_restore_the_budget_and_who_set_it(everything, tmp_path, monkeypatch):
    import test_errands
    from test_missions import missions, fill, ok
    import jarvis.weather

    monkeypatch.setattr(jarvis.weather, "locate", lambda *a, **kw: None)
    b = everything
    m = b.missions = missions(tmp_path, fill, ok(1, 2, 3))
    m.start("plan my Aqaba trip")
    test_errands.wait(m.errands)
    m.refresh()
    before = copy.deepcopy(m.missions)
    with b.deeds.request(new=True):
        assert "300 dollars" in m.handle("Set the mission budget to 300 dollars")
    assert m.missions != before
    undo(b)
    assert m.missions == before


def test_app_volume_at_the_limit_and_after_an_edit(everything):
    b, pc = everything, everything.actions.pc
    level = 97

    def volume(how, count):
        nonlocal level
        level = min(100, level + (count or 10)) if how == "up" else count
        return level

    pc.spotify_volume, pc.spotify_volume_now = volume, lambda: level
    say(b, "Turn Spotify up")
    assert level == 100
    undo(b)
    assert level == 97
    say(b, "Turn Spotify up")
    level = 42
    assert "changed since" in say(b, "undo that")
    assert level == 42


def test_reading_the_app_volume_never_uses_keys_or_changes_it(monkeypatch):
    from jarvis.actions import spotify_volume
    from test_spotify_volume import Shell

    monkeypatch.setattr(spotify_volume, "IS_WINDOWS", True)
    monkeypatch.setattr(spotify_volume, "_windows", lambda: [(7, "Music")])
    pc = Shell("0", "")
    assert spotify_volume.current(pc) == 0
    assert spotify_volume.current(pc) is None
    assert all("SetValue" not in s for s in pc.scripts)


def test_an_edited_layout_stays_after_reloading_the_journal(everything, tmp_path):
    b = everything
    b.deeds.path = tmp_path / "history.json"
    understood(b, "Save this layout as homework")
    restart(b, 2)
    first = b.workspaces.layouts["homework"][0]
    first["part"] = (first["part"][0] + .02, *first["part"][1:])
    edited = copy.deepcopy(b.workspaces.layouts)
    assert "changed since" in undo(b)
    assert b.workspaces.layouts == edited


def test_onedrives_own_files_are_ordinary_ones(tmp_path, monkeypatch):
    """A Desktop in OneDrive: every file and folder on it carries a reparse tag, on the disk or not."""
    from pathlib import Path
    from types import SimpleNamespace
    from jarvis import deed_files

    (tmp_path / "Physics").mkdir()
    (tmp_path / "Physics" / "beam.txt").write_text("a")
    real, tag = Path.lstat, [0x9000601A]

    def lstat(self):
        s = real(self)
        got = {k: getattr(s, k) for k in dir(s) if k.startswith("st_")}
        return SimpleNamespace(**{**got, "st_file_attributes": 0x400, "st_reparse_tag": tag[0]})

    monkeypatch.setattr(Path, "lstat", lstat)
    at = tmp_path / "Physics"
    assert deed_files.marks([(at, None)]) is not None
    deed_files.check_parents([at / "beam.txt"])
    tag[0] = 0xA0000003  # a junction
    assert deed_files.marks([(at, None)]) is None
    with pytest.raises(deed_files.ActionError):
        deed_files.check_parents([at / "beam.txt"])


def test_a_folder_of_films_is_not_read_through(tmp_path, monkeypatch):
    from jarvis import deed_files

    for n in range(6):
        (tmp_path / f"{n}.bin").write_bytes(b"x" * 1000)
    monkeypatch.setattr(deed_files, "READ", 2500)
    read = []
    real = deed_files.hashlib.file_digest
    monkeypatch.setattr(deed_files.hashlib, "file_digest", lambda f, how: read.append(f.name) or real(f, how))
    [mark] = deed_files.marks([(tmp_path, None)])
    assert len(read) == 2 and deed_files.marks([(tmp_path, None)]) == [mark]
    (tmp_path / "5.bin").write_bytes(b"y" * 1000)
    assert deed_files.marks([(tmp_path, None)]) != [mark]
