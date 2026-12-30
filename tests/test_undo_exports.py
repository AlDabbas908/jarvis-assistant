"""Check output bytes and the underlying study state, including grouped exports."""
import copy

import together
from test_deeds import jarvis, say  # noqa: F401
from test_draw_pictures import ASK as DRAW, b as drawing  # noqa: F401
from test_flashcards import b, make  # noqa: F401
from test_mind_map import with_map
from test_same_letter import ASK as LETTER
from test_table_from_picture import DATA, brain, pdf, ruled  # noqa: F401
from test_undo_everything import restart, undo


def snapshot(folder):
    return {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


def test_table_and_its_source(brain, tmp_path):
    source = tmp_path / "River.pdf"
    source.write_bytes(pdf(ruled(DATA)))
    brain.file_jobs.in_front_now = lambda: [str(source)]
    folder = brain.picture_tables.folder
    folder.mkdir()
    (folder / "Table.xlsx").write_bytes(b"earlier file")
    before = source.read_bytes(), snapshot(folder)
    say(brain, "Put this table from the PDF in Excel")
    assert snapshot(folder) != before[1]
    undo(brain)
    assert (source.read_bytes(), snapshot(folder)) == before


def test_only_the_published_letters_move(jarvis, tmp_path):
    folder = tmp_path / "Letters"
    folder.mkdir()
    together.letter_files(jarvis, folder)
    before = snapshot(folder)
    say(jarvis, LETTER)
    assert snapshot(folder) == before
    say(jarvis, "yes")
    assert len(snapshot(folder)) == len(before) + 2
    undo(jarvis)
    assert snapshot(folder) == before


def test_both_mind_map_files(jarvis, tmp_path):
    folder = jarvis.mind_maps.folder = tmp_path / "Maps"
    with_map(jarvis)
    before = snapshot(folder)
    say(jarvis, "Save the mind map as a picture")
    assert len(snapshot(folder)) == 2
    undo(jarvis)
    assert snapshot(folder) == before


def test_drawing_saved_with_permission(drawing, tmp_path):
    folder = tmp_path / "Pictures"
    before = snapshot(folder)
    together.owner(drawing, DRAW)
    assert "Save this picture" in say(drawing, "save it")
    assert snapshot(folder) == before
    say(drawing, "yes")
    assert list(snapshot(folder).values()) == [drawing.ask.png]
    undo(drawing)
    assert snapshot(folder) == before


def test_review_export_and_deck_are_separate_requests(b, tmp_path):
    b.deeds.path = tmp_path / "history.json"
    folder = b.flashcards.path.parent / "Flashcards"
    before = copy.deepcopy(b.flashcards.decks)
    make(b)
    made = copy.deepcopy(b.flashcards.decks)
    assert made != before
    say(b, "flip")
    say(b, "mark flashcard wrong")
    assert b.flashcards.decks != made
    undo(b)
    assert b.flashcards.decks == made
    files = snapshot(folder)
    say(b, "Put them in Anki")
    assert snapshot(folder) != files
    undo(b)
    assert snapshot(folder) == files and b.flashcards.decks == made
    assert "Chlorophyll" not in b.deeds.path.read_text() + b.deeds.about()
    restart(b, 16)
    undo(b)
    assert b.flashcards.decks == before


def test_subtitle_export_is_owned_by_the_worker(jarvis, tmp_path):
    from test_video_captions import opened, page, video, wait

    folder = tmp_path / "Movies"
    folder.mkdir()
    path = video(folder / "Day.mp4")
    editor = opened(path, jarvis.stage)
    editor.files.deeds = jarvis.deeds
    editor.path = tmp_path / "jobs.json"  # worker history lives outside the user's movie folder
    before = snapshot(folder)
    assert editor.from_page(jarvis.stage, page(jarvis.stage, "srt"))["ok"]
    wait(editor)
    assert snapshot(folder) != before
    undo(jarvis)
    assert snapshot(folder) == before


def test_caption_edits_stay_in_memory_and_restore_the_review(jarvis, tmp_path):
    from test_video_captions import opened, page, video

    editor = jarvis.video_captions = opened(video(tmp_path / "Day.mp4"), jarvis.stage)
    editor.files.deeds = jarvis.deeds
    job = editor._draft()
    state = lambda: (job["cues"], job["style"], job["start"])
    before = copy.deepcopy(state())
    sent = page(jarvis.stage, lines=["Private sentence", "Next line"])
    assert editor.from_page(jarvis.stage, sent)["ok"]
    assert state() != before
    assert "Private sentence" not in jarvis.deeds.path.read_text() + jarvis.deeds.about()
    undo(jarvis)
    assert state() == before
    assert not editor.from_page(jarvis.stage, sent)["ok"]


def test_timeline_three_formats_and_source_after_restart(jarvis, tmp_path):
    from test_timeline import say as timeline

    folder = tmp_path / "Reports"
    folder.mkdir(exist_ok=True)
    (folder / "Timeline.xlsx").write_bytes(b"older workbook")
    source = together.timeline_document(jarvis, tmp_path, "In 1908 a railway opened. In 1952 a library opened.")
    before = source.read_bytes(), snapshot(folder)
    assert "slide" in timeline(jarvis, "Turn this document into a timeline and a PowerPoint slide")
    assert len(snapshot(folder)) == len(before[1]) + 3
    assert "railway" not in jarvis.deeds.path.read_text() + jarvis.deeds.about()
    restart(jarvis, 20)
    undo(jarvis)
    assert (source.read_bytes(), snapshot(folder)) == before


def test_join_keeps_inputs_and_earlier_output(tmp_path, monkeypatch):
    from test_join_tables import pair

    folder = tmp_path / "Sheets"
    folder.mkdir()
    a, b = pair(folder)
    (folder / "Joined tables.xlsx").write_bytes(b"previous output")
    brain = together.selected_tables(tmp_path, monkeypatch, a, b, only="chatgpt", mac=True)
    before = snapshot(folder)
    assert "joined 3 rows" in together.owner(brain, "Put these spreadsheets together")
    assert len(snapshot(folder)) == len(before) + 1
    undo(brain)
    assert snapshot(folder) == before


def test_word_list_and_cards_are_separate_requests(jarvis, tmp_path):
    from test_selection import Selection, FakeDesk
    from test_word_list import answer, stub, make, TERM, EXTRA, TEXT

    jarvis.selection = Selection(FakeDesk(TEXT))
    stub(jarvis, answer(TERM, EXTRA))
    folder = jarvis.flashcards.path.parent / "Word lists"
    before = snapshot(folder), copy.deepcopy(jarvis.flashcards.decks)
    assert "2 terms" in make(jarvis, "Make a word list from this in Arabic too").text
    file = snapshot(folder)
    assert file != before[0]
    make(jarvis, "Turn them into flashcards")
    assert jarvis.flashcards.decks != before[1]
    undo(jarvis)
    assert (snapshot(folder), jarvis.flashcards.decks) == (file, before[1])
    undo(jarvis)
    assert (snapshot(folder), jarvis.flashcards.decks) == before
    assert "Osmosis" not in jarvis.deeds.path.read_text() + jarvis.deeds.about()


def test_colour_code_replaces_text_without_retaining_either(jarvis, monkeypatch):
    from test_selection import Selection

    desk = jarvis.copied.desk
    jarvis.selection = Selection(desk)
    jarvis.copied.copy("A private note about maps")
    before = desk.clip
    monkeypatch.setattr(desk, "put_on_clipboard", lambda text, passing=False: desk.put("text", text))
    jarvis.screen_help.eyes.colour_at_pointer = lambda pc: (15, 76, 92)
    try:
        say(jarvis, "What colour is this?")
        assert desk.clip == ("text", "#0F4C5C")
        undo(jarvis)
        assert desk.clip == before
        for word in (before[1], "#0F4C5C"):
            assert word not in jarvis.deeds.path.read_text() + jarvis.deeds.about()
    finally:
        jarvis.what_colour.forget()
