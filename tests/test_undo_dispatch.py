"""Exercise the journal against the feature suites' stand-ins without a live app or account."""
import copy

import pytest
from test_deeds import do, jarvis, say  # noqa: F401
from test_game_tuner import world  # noqa: F401
from test_guide import understood
from test_mods import w  # noqa: F401
from test_undo_everything import undo
from jarvis.actions import Action, noted


def back(b, kind):
    entry = b.deeds.items[-1]
    assert entry.how["do"] == kind
    answer = b.deeds.undo([entry])
    if b.actions.awaiting():
        answer = say(b, "yes")
    assert entry.undone, answer


@pytest.mark.parametrize("kind, words", [
    ("reaction", "When Mum replies, open my calendar"),
    ("legion_job", "Send the legion to compare five days in Rome, Athens and Istanbul"),
    ("errand_job", "Write me an economics IA, do the research, perfect it and grade it"),
])
def test_journal_also_works_without_a_special_followup(jarvis, monkeypatch, kind, words):
    for worker in (jarvis.legion, jarvis.errands):
        monkeypatch.setattr(worker, "_go", lambda: None)
    before = copy.deepcopy(jarvis.deeds._look()[kind])
    understood(jarvis, words)
    assert jarvis.deeds._look()[kind] != before
    back(jarvis, kind)
    assert jarvis.deeds._look()[kind] == before


def test_game_configuration(jarvis, world):
    jarvis.game_tuner = world.tuner
    before = world.ini.read_bytes()
    world.say("make this game run smoother")
    world.yes()
    receipt = world.deeds[-1]
    assert receipt["do"] == "game_tuner"
    jarvis.deeds.did("changed the game options", receipt)
    back(jarvis, "game_tuner")
    world.open = False
    world.until(lambda: not world.tuner._watching)
    assert world.ini.read_bytes() == before


def test_mod_and_its_dependencies(jarvis, w):
    from test_mods import tree

    jarvis.mods = w.mods
    before = tree(w.caves)
    w.say("add more lamps to caves")
    w.yes()
    assert tree(w.caves) != before
    jarvis.deeds.did(*w.deeds[0])
    back(jarvis, "mods")
    assert tree(w.caves) == before


def test_setup_preferences(jarvis, tmp_path):
    from test_new_pc import make
    from jarvis import new_pc_settings

    n = jarvis.new_pc = make(tmp_path, has={"dark": False, "mouse_speed": 10})
    before = copy.deepcopy(n.computer.has)
    now = {"dark": True, "mouse_speed": 12}
    new_pc_settings.write(n.computer, now)
    assert n.computer.has == now
    jarvis.deeds.did("changed two preferences", {"do": "new_pc", "was": before, "now": now})
    back(jarvis, "new_pc")
    assert n.computer.has == before


def test_essay_layout_and_history(tmp_path):
    from test_essay import window

    b, word = window(tmp_path)
    state = lambda: (word.Name, word.note, list(word.records))
    before = state()
    say(b, "Set this out properly in the open one")
    assert state() != before
    back(b, "essay")
    assert state() == before


def test_correction(jarvis):
    from test_corrections import correct, meant

    before = copy.deepcopy(jarvis.corrections.items)
    correct(jarvis, "Always answer me in metric", meant("I'll always answer in metric."))
    assert jarvis.corrections.items != before
    back(jarvis, "correction")
    assert jarvis.corrections.items == before


def test_created_playlist(jarvis, tmp_path):
    from test_playlist_maker import maker, NEW, URI

    m, service = maker(tmp_path, NEW, [("remove_from_library", {"uri": URI})])
    jarvis.playlists.ask, jarvis.playlists.play = service, m.play
    before = set(service.library)
    words = "make me an hour of calm study music"
    jarvis.answer(words, jarvis.local_route(words))
    assert service.library == before | {URI}
    back(jarvis, "forget_playlist")
    assert service.library == before


def test_app_and_unsaved_work_are_distinct(jarvis):
    apps = {"Notes"}
    jarvis.actions.pc.open = apps.add
    before = apps.copy()
    apps.remove("Notes")
    noted.after_yes(jarvis.actions, Action("close_app", target="Notes"), "Closed.", {})
    assert "unsaved" in jarvis.deeds.items[-1].back or "wasn't saved" in jarvis.deeds.items[-1].back
    back(jarvis, "open")
    assert apps == before


def test_current_window_undo_uses_a_stand_in(jarvis, monkeypatch):
    pc = jarvis.actions.pc
    edits = ["Earlier"]
    before = list(edits)
    pc.front_title = lambda: "River notes"
    pc.type_text = edits.append
    pc.press = lambda key: edits.pop() if key == "ctrl+z" else pytest.fail(key)
    monkeypatch.setattr("jarvis.headsup.input_seconds", lambda **kw: 30)
    do(jarvis, dict(tool="type_text", text="More"))
    assert edits == ["Earlier", "More"]
    undo(jarvis)
    assert edits == before


def test_legacy_screenshot_requires_its_exact_timestamp(jarvis, tmp_path, monkeypatch):
    import jarvis.deeds_kept as kept

    picture = tmp_path / "Dawn.png"
    monkeypatch.setattr(kept, "captures", lambda: {picture})
    picture.write_bytes(b"picture")
    jarvis.deeds.did("took a screenshot", {"do": "screenshot", "at": picture.stat().st_mtime})
    back(jarvis, "screenshot")
    assert not picture.exists()


@pytest.mark.parametrize("moved", [False, True])
def test_mode_restores_only_an_unchanged_layout(jarvis, moved):
    ws, desk = jarvis.workspaces, jarvis.did.desk
    ws.modes["study"] = {"open": ["Chrome", "Spotify"]}
    state = lambda: (desk.snapshot(), copy.deepcopy(ws._on))
    before = state()
    do(jarvis, dict(tool="arrange_windows", target="Study mode"))
    assert state() != before
    if moved:
        desk.all[0].rect = (10, 10, 200, 200)
        manual = state()
        assert "changed since" in say(jarvis, "undo that")
        assert state() == manual
    else:
        back(jarvis, "mode_off")
        assert state() == before
