"""File jobs, feature switches and approvals on one isolated desktop."""
import errno

import pytest

import together
from test_file_jobs import say
from test_join_tables import uncertain

from jarvis import file_io, timeline, word_list
from jarvis.config import read_settings
from jarvis.conversation import hidden, unkept
from jarvis.join_tables import Columns
from jarvis.workbook_tables import Sheet


@pytest.mark.parametrize("section,key", [
    ("file_jobs", "pdf_stamps"), ("file_jobs", "gifs"), ("teleprompter", "enabled"),
    ("what_colour", "enabled"), ("app_shortcuts", "look_up"), ("app_shortcuts", "enabled"),
    ("word_list", "enabled"), ("timeline", "enabled"), ("join_tables", "enabled"), ("clean_table", "enabled"),
])
def test_text_cannot_enable_a_disabled_feature(tmp_path, section, key):
    (tmp_path / "settings.yaml").write_text(f"{section}: {{{key}: 'false'}}")
    assert read_settings(tmp_path)[section][key] is False  # the word is what the user meant, and never counts as on
    (tmp_path / "settings.yaml").write_text(f"{section}: {{{key}: 'not for me'}}")
    with pytest.raises(ValueError):
        read_settings(tmp_path)


def test_cross_script_headings_need_a_choice(tmp_path):
    columns = Columns([Sheet(tmp_path / "Left.csv", "", ("مُحمَّد",)), Sheet(tmp_path / "Right.csv", "", ("Mohammed",))])
    assert len(columns.pairs) == 1 and "Mohammed" not in hidden(columns.question())
    assert len(columns.layout(set())[0]) == 3
    assert len(columns.layout({1})[0]) == 2


def test_new_file_request_cannot_use_an_old_table_approval(tmp_path, monkeypatch):
    b = together.selected_tables(tmp_path, monkeypatch, *uncertain(tmp_path))
    assert "Which headings" in b.instant("Join these tables").text
    old = b.actions.pending
    assert "own answer" in b.actions.answer_pending(unkept("yes"))
    b.cfg.raw["user_real_name"] = ""
    pdf = together.selected_pdf(b)
    assert "Which name" in say(b, "Put my name on every page")
    assert b.actions.pending is not old
    b.instant("yes")
    assert not list(tmp_path.glob("Joined tables*")) and not b.file_jobs.made and pdf.exists()


def test_table_flush_failure_does_not_publish_a_copy(tmp_path, monkeypatch):
    paths = uncertain(tmp_path)
    b = together.selected_tables(tmp_path, monkeypatch, *paths)
    assert "Which headings" in b.instant("Join these tables").text
    before = {p: p.read_bytes() for p in paths}

    def fail(fd):
        raise OSError(errno.ENOSPC, "lantern")

    monkeypatch.setattr(file_io.os, "fsync", fail)
    assert "lantern" not in b.instant("yes").text
    assert all(p.read_bytes() == data for p, data in before.items())
    assert not list(tmp_path.glob("Joined tables*")) and not list(tmp_path.glob(".jarvis-*"))


def test_timeline_finishes_all_writes_before_publishing(tmp_path, monkeypatch):
    def fail(part):
        if part.suffix == ".xlsx":
            raise OSError(errno.ENOSPC, "out of space")

    monkeypatch.setattr(file_io, "sync", fail)
    with pytest.raises(OSError):
        timeline.save(tmp_path, {".png": b"picture", ".xlsx": b"table"})
    assert not list(tmp_path.iterdir())


def test_word_list_rejects_an_embedded_or_duplicated_answer():
    from test_word_list import TERM, TEXT, answer

    valid = answer(TERM)
    for bad in ("unrelated words " + valid, '{"entries":[],' + valid[1:]):
        assert word_list.extract([("Page 1", TEXT)], 1, False, lambda *args: bad) == ([], True)


def test_queued_name_cannot_answer_a_later_pdf_question(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    b.cfg.raw["user_real_name"] = ""
    path = together.selected_pdf(b)
    late = together.queued_answer(b, "use Mira Quill")
    assert "Which name" in say(b, "Put my name on every page")
    late()
    assert not b.file_jobs.made and not list(path.parent.glob("Booklet *pdf"))


def test_table_cleanup_flags_transliterations_without_changing_either_row(tmp_path):
    from jarvis.clean_table import Column, prepare

    names = ["Mira Quill", "ليلى", "Layla"]
    sheet = Sheet(tmp_path / "List.csv", "CSV", ("Name",), [(i, (name,)) for i, name in enumerate(names, 2)])
    result = prepare(sheet, [Column("Name", names)])
    assert [row[0] for row in result.rows] == names
    assert [(a, b) for a, b, _ in result.review] == [(3, 4)]


@pytest.mark.parametrize("source", ["whatsapp", "phone", "remote", "guard"])
def test_table_selection_stays_at_the_unlocked_computer(tmp_path, monkeypatch, source):
    b = together.selected_tables(tmp_path, monkeypatch, *uncertain(tmp_path))
    if source == "remote":
        monkeypatch.setattr(b.remote, "at_it", lambda: True)
    elif source == "guard":
        monkeypatch.setattr(b.guard, "state", "watching")
    else:
        b.actions.last_moment.source = source
    for job, words in ((b.join_tables, "Join these tables"), (b.clean_table, "Clean up this table")):
        assert "at the computer" in job.handle(words)
        assert not b.actions.awaiting()


def test_remote_control_starts_while_waiting_for_the_table_answer(tmp_path, monkeypatch):
    b = together.selected_tables(tmp_path, monkeypatch, *uncertain(tmp_path))
    assert "Which headings" in b.instant("Join these tables").text
    monkeypatch.setattr(b.remote, "at_it", lambda: True)
    b.actions.answer_pending("yes")
    assert not list(tmp_path.glob("Joined tables*"))
