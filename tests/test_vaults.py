"""Answers from the user's notes: what is read and whose, finding passages, opening notes, and saying when there is nothing."""
import re
import zipfile

import pytest
from test_actions import FakeOutlook, FakePC
from test_quiz import Model
from test_repeating import respond

from jarvis.actions import ActionRunner
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.revision_notes import RevisionNotes
from jarvis.stream import SpeechStream
from jarvis.vault_answers import VaultAnswers, about_notes, make_vault_answers
from jarvis.vault_index import Library, is_me, passages, subject_in, words_of

IONIC = "Ionic bonding is the electrostatic attraction between oppositely charged ions in a giant lattice."


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def pool(tmp_path):
    """Two vaults laid out as his are, and things beside and inside them that must stay out."""
    root = tmp_path / "Vaults"
    chem, econ = root / "Chemistry" / "Chemistry", root / "Economics" / "Economics"
    put(chem / ".obsidian" / "app.json", "{}")
    put(chem / "Topics" / "Structure 2 - Models of Bonding.md",
        f"---\nsummary: \"x\"\n---\n# Structure 2\n\n**Related:** [[Home]]\n\n## The ionic model\n\n{IONIC} See [[Lattice|the lattice]].\n\n"
        "## The metallic model\n\nMetals conduct because their delocalised electrons are free to move through the lattice.\n")
    put(chem / "Home.md", "# Home\n\n" + "Ionic bonding, covalent bonding, metallic bonding: see the topic notes for all of these.\n")
    put(chem / "Past Papers" / "2019" / "Paper 1.md", "Which statement about ionic bonding is correct in this question from the past paper?")
    put(chem / "Work" / "Ryan - Ionic bonding.md", "RYANSWORK ionic bonding is what I wrote my own investigation about this year.")
    put(chem / "Work" / "Mhd - Lattice energy.md", "My own summary: lattice enthalpy grows with the charge on the ions and falls with their radius.")
    put(chem / "Topics" / "Shared.md", "---\nauthor: Ryan\n---\nRYANSWORK more ionic bonding from somebody else entirely, in a note.")
    put(chem / "_Review" / "Old.md", "OLDCOPY ionic bonding is described here in an old copy of the note.")
    put(chem / "IB Library" / "Oxford Chemistry.md", "## Bonding\n\n" + "\n\n".join(
        f"In section {i} the textbook goes on about ionic bonding, its lattices and their many uses in industry." for i in range(60)))
    put(econ / "Units" / "Elasticities.md", "# PED\n\nPrice elasticity of demand measures how far quantity demanded responds to a change in price.")
    put(econ / "Extra" / "Ryan - Trade essay.md", "RYANSWORK an essay on ionic bonding and trade, left in another folder of the vault.")
    put(chem / "Topics" / "Structure 2 - Models of Bonding 2.md", f"# Structure 2\n\n## The ionic model\n\nAn earlier copy. {IONIC}\n")
    put(root / "notes" / "Private.md", "SOMEONEELSES ionic bonding data belonging to another student, not in a vault.")
    slides = chem / "Course Files" / "Redox lesson.pptx"
    slides.parent.mkdir()
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    with zipfile.ZipFile(slides, "w") as z:
        for i, text in ((1, "Welcome to the lesson on redox chemistry, please sit down quietly"), (2, "Oxidation is the loss of electrons and reduction is the gain of electrons")):
            z.writestr(f"ppt/slides/slide{i}.xml", f'<p xmlns:a="{a}"><a:p><a:t>{text}</a:t></a:p></p>')
    (chem / "Course Files" / "Broken.docx").write_bytes(b"not a zip")
    (chem / "Course Files" / "Titration scan.pdf").write_bytes(b"%PDF scanned")
    put(root / "_Claude" / "Text Copies" / "Chemistry" / "Lab" / "Titration scan.pdf.txt", "Rinse the burette with the solution it will hold before the titration begins.")
    return root


@pytest.fixture
def library(tmp_path):
    lib = Library(tmp_path / "w" / "index.db", [pool(tmp_path)], me="Mohammed")
    lib.done = lib.update()
    return lib


# ---------- what is read ----------
def test_finds_the_note_before_the_textbook(library):
    found = library.search("what do my notes say about ionic bonding")
    assert found[0].title == "Structure 2 - Models of Bonding" and found[0].place == "The ionic model" and found[0].vault == "Chemistry"
    assert "oppositely charged" in found[0].text and "the lattice" in found[0].text and "Related" not in found[0].text
    assert any(p.kind == "book" for p in found) and sum(p.kind == "book" for p in found) <= 3


def test_other_peoples_work_past_papers_and_loose_folders_stay_out(library):
    everything = " ".join(p.text for p in library.search("ionic bonding", n=500, per_file=500))
    assert IONIC in everything
    for word in ("RYANSWORK", "OLDCOPY", "SOMEONEELSES", "past paper"):
        assert word not in everything
    assert library.search("lattice enthalpy radius")[0].kind == "own"


def test_copies_of_a_note_count_once(library):
    titles = [p.title for p in library.search("ionic bonding") if p.place == "The ionic model"]
    assert len(titles) == 1


def test_slides_scans_and_damaged_files(library):
    assert library.done["failed"] == 1
    p = library.search("oxidation loss of electrons")[0]
    assert (p.place, p.kind) == ("slide 2", "course")
    p = library.search("rinse the burette")[0]
    assert p.path.endswith("Titration scan.pdf") and p.kind == "course"  # the text copy is read, the real file is named


def test_nothing_in_the_vaults_is_changed(tmp_path):
    root = pool(tmp_path)
    look = lambda: {p: (p.stat().st_mtime_ns, p.is_dir() or p.read_bytes()) for p in root.rglob("*")}  # noqa: E731
    before = look()
    lib = Library(tmp_path / "index.db", [root], me="Mohammed")
    lib.update()
    lib.search("ionic bonding")
    assert look() == before


def test_only_changes_are_read_again(library):
    root = library.folders[0]
    assert library.update()["read"] == 0
    put(root / "Economics" / "Economics" / "Units" / "Tariffs.md", "A tariff is a tax on imports, and it raises the domestic price of the good.")
    for old in (root / "Chemistry" / "Chemistry" / "Topics").glob("Structure 2*"):
        old.unlink()
    done = library.update()
    assert (done["read"], done["gone"]) == (1, 2)
    assert library.search("tariff")[0].title == "Tariffs"
    assert all(p.kind == "book" or p.title == "Home" for p in library.search("ionic bonding"))


def test_a_missing_drive_empties_nothing(library):
    root = library.folders[0]
    root.rename(root.with_name("Unplugged"))
    library.update()
    assert library.search("ionic bonding")


def test_no_index_yet(tmp_path):
    lib = Library(tmp_path / "none.db", [tmp_path])
    assert not lib.ready and lib.search("ionic bonding") == [] and lib.vaults() == []
    assert "still reading" in VaultAnswers(lib).look_up("what do my notes say about bonding")[1]


def test_pdfs(tmp_path):
    pdfium = pytest.importorskip("pypdfium2")
    pdf = pdfium.PdfDocument.new()
    pdf.new_page(200, 200)
    put(tmp_path / "Notes" / "x.md", "Something else that is long enough to be a passage of its own here.")
    pdf.save(tmp_path / "Notes" / "Blank scan.pdf")
    (tmp_path / "Notes" / "Bad.pdf").write_bytes(b"nonsense")
    lib = Library(tmp_path / "i.db", [tmp_path / "Notes"])
    assert lib.update()["failed"] == 1 and lib.ready
    assert lib.update()["read"] == 0


@pytest.mark.parametrize("name, me, yes", [("Mhd", "Mohammed", True), ("mohammed", "Mohammed", True), ("Ryan", "Mohammed", False), ("Hamza", "Mohammed", False),
                                           ("Unattributed", "Mohammed", False), ("Masa", "Mohammed", False), ("Mhd", "", False), ("", "Mohammed", False)])
def test_whose_work(name, me, yes):
    assert is_me(name, me) is yes


def test_words_and_subjects():
    vaults = ["Chemistry", "Computer Science", "Math AA", "Arabic B", "Biology"]
    assert words_of("What do my notes say about ionic bonding?") == ["ionic", "bonding"]
    assert subject_in(words_of("what do my chem notes say about acids"), vaults) == ("Chemistry", ["acids"])
    assert subject_in(words_of("in my CS notes what is a stack"), vaults) == ("Computer Science", ["stack"])
    assert subject_in(words_of("what do my maths notes say about vectors"), vaults) == ("Math AA", ["vectors"])
    assert subject_in(words_of("arabic poetry"), vaults) == ("Arabic B", ["poetry"])
    assert subject_in(["entropy"], vaults) == ("", ["entropy"])


def test_long_paragraphs_are_cut_and_nothing_is_lost():
    text = "word " * 1500
    out = passages([("Top", text)])
    assert len(out) > 4 and all(len(t) < 1600 for _, t in out) and sum(t.count("word") for _, t in out) == 1500


# ---------- which requests ----------
@pytest.mark.parametrize("text", [
    "What do my notes say about ionic bonding?", "Jarvis, what does my economics textbook say about monopolies", "according to my notes what is entropy",
    "Can you check my physics notes for the Compton effect?", "look up photosynthesis in my vault", "Explain redox using my notes", "how do my notes define elasticity",
    "do my notes mention the Treaty of Versailles", "what did my teacher's slides say about tariffs", "Search my chemistry vault for lattice enthalpy",
    "tell me what my notes say about the message of the poem", "ask Claude what my notes say about redox"])
def test_questions_for_the_notes(text):
    assert about_notes(text)


@pytest.mark.parametrize("text", [
    "What is ionic bonding?", "open my physics vault", "quiz me on chemistry from my notes", "add milk to my notes", "write notes on ionic bonding", "take a note",
    "what do my notes say", "remember that Omar is my cousin", "email my notes to Omar", "make me some notes on what tariffs are", "find the notes I downloaded yesterday",
    "what's on my calendar", "open Obsidian", "message Omar what my notes say about redox", "Tell Omar what my notes say about redox"])
def test_other_requests(text):
    assert not about_notes(text)


# ---------- through Jarvis ----------
class PC(FakePC):
    def _start(self, target):
        self.calls.append(("start", target))


def jarvis(library, *replies):
    cfg = load_config()
    cfg.router["mode"] = "rules"
    model = Model(*replies)
    brain = Brain(cfg, ask=model, actions=ActionRunner(PC(), FakeOutlook(), settle_seconds=0))
    brain.vault = make_vault_answers(cfg, library, start=brain.actions.pc._start)
    library.refresh = lambda *a, **k: None
    return brain, model, brain.actions.pc


def say(brain, text):
    return brain.instant(text) or brain.answer(text, brain.local_route(text) or brain.route(text))


def test_answers_and_opens_the_note(library):
    brain, model, pc = jarvis(library, "Your note on Structure 2 says it is attraction between opposite ions.\n[[source: 1]]", "It says metals conduct. [[source: 1]]")
    r = say(brain, "What do my notes say about ionic bonding?")
    assert r.decision.route == "vault" and r.text == r.spoken == "Your note on Structure 2 says it is attraction between opposite ions."
    assert IONIC in model.prompts[0] and "Price elasticity" not in model.prompts[0] and "RYANSWORK" not in model.prompts[0]
    assert say(brain, "which note was that").text.startswith("Structure 2 - Models of Bonding, your note in Chemistry, under The ionic model")
    assert say(brain, "Open it").text == "Opening Structure 2 - Models of Bonding."
    kind, target = pc.calls[-1]
    assert kind == "start" and re.match(r"obsidian://open\?path=.*Structure%202%20-%20Models%20of%20Bonding\.md$", target)
    say(brain, "What about the metallic model?")
    assert "delocalised electrons" in model.prompts[1]


def test_the_source_the_model_names_is_the_one_opened(library):
    brain, model, pc = jarvis(library, "The textbook has it. [[source: 2]]")
    say(brain, "what do my notes say about ionic bonding")
    second = re.search(r'number="2" name="([^"]+)"', model.prompts[0])[1]
    assert second in say(brain, "open that note").text


def test_a_textbook_question_is_answered_from_the_textbook(library):
    brain, model, pc = jarvis(library, "Your textbook goes on about it. [[source: 1]]")
    say(brain, "what does my chemistry textbook say about ionic bonding")
    assert "Oxford Chemistry" in model.prompts[0] and "Structure 2" not in model.prompts[0]


def test_nothing_there_needs_no_model(library):
    brain, model, pc = jarvis(library)
    assert "found nothing on that in your notes" in say(brain, "what do my notes say about the Bolshevik uprising").text and not model.prompts


def test_open_it_later_is_not_about_the_note(library):
    brain, model, pc = jarvis(library, "It says so. [[source: 1]]")
    say(brain, "what do my notes say about ionic bonding")
    brain.history.append(("hello", "Good evening."))
    assert brain.vault.handle("open it", brain.history) is None


def test_which_note_and_opening_by_topic(library):
    brain, model, pc = jarvis(library)
    assert say(brain, "Which note covers elasticity of demand?").text.startswith("Elasticities in Economics. Say open it")
    assert say(brain, "open it").text == "Opening Elasticities."
    assert say(brain, "Open my notes on ionic bonding").text == "Opening Structure 2 - Models of Bonding."
    assert brain.vault.handle("open my notes on chemistry", brain.history) is None  # the vault itself, or a file
    assert not model.prompts


def test_slides_open_in_their_own_program(library):
    brain, model, pc = jarvis(library, "The slides say loss of electrons. [[source: 1]]")
    say(brain, "what do my teacher's slides say about oxidation and reduction")
    assert say(brain, "open the slides").text == "Opening Redox lesson. It's on slide 2."
    assert pc.calls[-1][1].endswith("Redox lesson.pptx")


def test_through_the_main_loop(library):
    brain, model, pc = jarvis(library, "Your notes don't cover that. [[source: 0]]")
    respond(brain, "what do my notes say about ionic bonding in space")
    assert brain.history[-1][1] == "Your notes don't cover that."


def test_the_source_line_is_never_spoken():
    s = SpeechStream()
    for piece in ("Your note says it is an attraction between ions. ", "[[sou", "rce: 1]]"):
        s.feed(piece)
    s.close()
    assert s.text == "Your note says it is an attraction between ions."


def test_switched_off_or_no_folder(tmp_path):
    cfg = load_config()
    cfg.raw["vaults"] = {"enabled": False}
    assert Brain(cfg, ask=Model(), actions=None).vault is None and "vault" not in cfg.routes
    cfg = load_config()
    cfg.raw["vaults"] = {"build": {"enabled": False}}
    assert Brain(cfg, ask=Model(), actions=None).vault is None and "vault" not in cfg.routes
    cfg = load_config()  # no notes yet, but he can make some: then he answers from them without being restarted
    cfg.raw["vaults"] = {"build": {"folder": str(tmp_path / "vaults")}}
    brain = Brain(cfg, ask=Model(), actions=None)
    assert "build me a vault" in brain.vault.look_up("what do my notes say about cells")[1] and brain.local_route("what do my notes say about cells").route != "vault"
    (tmp_path / "vaults" / "Biology" / ".obsidian").mkdir(parents=True)
    assert brain.vault.library.folders == [tmp_path / "vaults"] and brain.local_route("what do my notes say about cells").route == "vault"


# ---------- the quiz ----------
def test_the_quiz_uses_the_index(library):
    notes = RevisionNotes(library.folders, library)
    assert "oppositely charged" in notes.find("quiz me on ionic bonding") and "RYANSWORK" not in notes.find("quiz me on ionic bonding")
    assert "[Chemistry: " in notes.find("Quiz me on chemistry") and "elasticity" not in notes.find("Quiz me on chemistry")
    assert notes.find("quiz me on the French Revolution") == ""


def test_a_question_about_notes_on_the_ia_still_goes_to_the_notes(library):
    brain, model, pc = jarvis(library)
    assert brain.local_route("What do my notes say about lattice enthalpy in my chemistry IA?").route == "vault"


def test_a_word_file_made_in_word_on_the_web(tmp_path):
    import zipfile

    from jarvis.revision_notes import _read
    from jarvis.vault_index import read

    p = tmp_path / "IA.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/_rels/document2.xml.rels", "<x/>")
        z.writestr("word/document2.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Tariffs</w:t></w:r></w:p></w:body></w:document>')
    assert read(p)[1] == [("", "Tariffs")] and _read(p) == "Tariffs"


def test_a_vaults_folder_at_home_is_found_by_itself(tmp_path, monkeypatch):
    from jarvis.vault_index import note_folders

    monkeypatch.setattr("jarvis.vault_index.USUAL", tmp_path / "Vaults")
    cfg = load_config()
    cfg.raw["vaults"], cfg.raw["quiz"] = {"enabled": True, "folders": []}, {}
    assert note_folders(cfg) == []
    (tmp_path / "Vaults").mkdir()
    assert note_folders(cfg) == [tmp_path / "Vaults"]
    cfg.raw["quiz"] = {"notes_folder": str(tmp_path / "Mine")}
    assert note_folders(cfg) == [tmp_path / "Mine"]


def test_with_no_folder_of_notes_he_says_where_to_put_them(tmp_path, monkeypatch):
    from jarvis.my_notes import MyNotes

    monkeypatch.setattr("jarvis.vault_index.USUAL", tmp_path / "Vaults")
    cfg = load_config()
    cfg.raw["vaults"], cfg.raw["quiz"] = {"enabled": True, "folders": []}, {}
    brain = Brain(cfg, ask=lambda *a, **k: "", actions=None)
    brain.use_my_notes(MyNotes(tmp_path / "notes.txt"))
    assert "called Vaults" in brain._about_my_notes("what do my notes say about elasticity").text
    brain.my_notes.handle("note this down: elasticity is on the test")  # his spoken notes may be what is meant
    assert "called Vaults" not in brain._about_my_notes("what do my notes say about elasticity").text


# ---------- the vaults he makes himself (vault_maker.py) ----------
def own_vault(tmp_path, name="Biology"):
    at = tmp_path / "own" / name
    (at / ".obsidian").mkdir(parents=True)
    put(at / "Topics" / "Cells.md", "---\njarvis: Cells\n---\n**Related:** [[Home]]\n\n## Key points\n- The glimmer membrane is made of two layers of zorblipids, and keeps salt out. ([Cells.pdf](../Course%20Files/Cells.pdf))")
    put(at / "My Work" / "Sam - Essay.md", "My own essay about the glimmer membrane, and why it matters to every cell there is.")
    return at


def test_a_first_vault_of_his_leaves_the_others_as_they_were(tmp_path):
    root, db = pool(tmp_path), tmp_path / "w" / "i.db"
    lib = Library(db, [root], me="Mohammed")
    lib.update()
    n = len(lib.contents())
    lib = Library(db, [root], me="Mohammed", own=tmp_path / "own")
    assert lib.update()["read"] == 0 and lib.folders == [root]  # nothing read again
    at = own_vault(tmp_path)
    assert lib.folders == [root, tmp_path / "own"] and lib.update(only_own=True)["read"] == 2 and len(lib.contents()) == n + 2
    assert {p.kind for p in lib.search("glimmer membrane")} == {"note", "own"}  # in his own, everything is the user's
    assert lib.update() == {"read": 0, "kept": lib.update()["kept"], "gone": 0, "failed": 0}
    import shutil

    shutil.rmtree(at)
    assert lib.update()["gone"] == 2 and lib.search("glimmer membrane") == []


def test_the_reader_of_its_own_knows_of_them_too(tmp_path):
    own_vault(tmp_path)
    lib = Library(tmp_path / "w" / "i.db", [], own=tmp_path / "own")
    lib.refresh(every=0)
    assert lib._worker.wait(60) == 0 and lib.ready and lib.vaults() == ["Biology"]


def test_a_note_opens_on_his_display_when_obsidian_cannot(tmp_path, monkeypatch):
    at, opened = own_vault(tmp_path), []
    lib = Library(tmp_path / "w" / "i.db", [], own=tmp_path / "own")
    lib.update()
    answers = VaultAnswers(lib, start=opened.append)
    answers.on_display = True
    assert answers.handle("open my notes on the glimmer membrane") == "Here's Cells, on your display."
    assert answers.card["title"] == "Cells" and answers.card["text"].startswith("## Key points") and "zorblipids" in answers.card["text"] and not opened
    monkeypatch.setattr("jarvis.vault_answers.obsidian_has", lambda folder: folder == at)
    answers.handle("open my notes on the glimmer membrane")
    assert opened[0].startswith("obsidian://open?path=") and answers.card is None


def test_a_text_file_saved_as_utf_16(tmp_path):
    from jarvis.vault_index import read

    (tmp_path / "a.txt").write_text("Café notes\non bonding", encoding="utf-16")
    (tmp_path / "b.txt").write_text("Café notes\r\non bonding", encoding="utf-8-sig", newline="")
    assert read(tmp_path / "a.txt") == read(tmp_path / "b.txt") == ("", [("", "Café notes\non bonding")])
