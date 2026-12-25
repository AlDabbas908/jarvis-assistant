"""Vaults he makes from the user's files. All of the material is made up, and the model is a stand-in that quotes the passages it is given."""
import json
import re
import shutil
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from jarvis.codex_backend import CodexError
from jarvis.files import Files, Index
from jarvis.vault_files import Vault, add, clean_name, gather, link, read_apart
from jarvis.vault_index import Library
from jarvis.vault_maker import DROP, VaultMaker, _numbers, _tidy_text, subject_of

CELLS = """# Cell membranes
The glimmer membrane is made of two layers of zorblipids, and lets water through but not salt.

It is 7 nanometres thick, and was first drawn by Ada Quill in 1931.

# Energy in cells
Mitochondria release energy from glucose, which the cell keeps as a store called plimmer.
"""
LEAVES = "Photosynthesis happens in the chloroplast, where blue light is taken in by velladine. " * 3 + "It needs carbon dioxide, and stops below four degrees."


def pdf(path: Path, pages):
    """A real PDF with these words on its pages."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}] /Count {len(pages)} >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, words in enumerate(pages):
        lines = " ".join(f"({line}) Tj 0 -14 Td" for line in re.findall(r".{1,80}(?: |$)", words))
        stream = f"BT /F1 11 Tf 40 760 Td {lines} ET"
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {5 + 2 * i} 0 R /Resources << /Font << /F1 3 0 R >> >> >>",
                    f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objects, 1):
        at.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010} 00000 n \n".encode() for a in at)
    path.write_bytes(out + f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())


def slides(path: Path, pages):
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    with zipfile.ZipFile(path, "w") as z:
        for i, words in enumerate(pages, 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f'<x xmlns:a="{a}"><a:p><a:r><a:t>{words}</a:t></a:r></a:p></x>')


class Model:
    """Sorts by a word in the passages, and makes a point of each sentence."""
    TOPICS = {"membrane": "Cell membranes", "quill": "Cell membranes", "mitochondria": "Respiration", "photosynthesis": "Photosynthesis", "enzyme": "Enzymes"}

    def __init__(self):
        self.prompts, self.fail, self.before = [], [], lambda prompt: None

    def __call__(self, prompt, output_schema=None):
        self.prompts.append(prompt)
        self.before(prompt)
        if self.fail:
            e = self.fail.pop(0)
            if isinstance(e, Exception):
                raise e
            if e is not None:
                return e
        inside = re.search(r"<passages>\n(.*)\n</passages>", prompt, re.S)[1]
        if "topics" in output_schema["properties"]:
            topics = {}
            for n, words in re.findall(r"^(\d+)\. (.*)$", inside, re.M):
                for word, title in self.TOPICS.items():
                    if word in words.lower():
                        topics.setdefault(title, []).append(n)
                        break  # the first that fits
            return json.dumps({"topics": [{"title": t, "what": f"about {t.lower()}", "passages": p} for t, p in topics.items()], "leave_out": []})
        points = [{"text": s.strip(), "from": [int(n)]} for n, words in re.findall(r"^\[(\d+)\] [^\n]*\n(.*?)(?=\n\n\[\d+\] |\Z)", inside, re.S | re.M)
                  for s in re.split(r"(?<=\.)\s+", words) if s.strip()]
        points += [{"text": "Something from nowhere.", "from": []}, {"text": "Something from a passage there isn't.", "from": [99]}]
        return json.dumps({"summary": "A topic.", "sections": [{"heading": "Key points", "points": points}], "related": ["Respiration", "Astrology"]})


@pytest.fixture
def notes(tmp_path):
    """A folder of a friend's files."""
    at = tmp_path / "Documents" / "Bio notes"
    (at / "Unit 2").mkdir(parents=True)
    (at / "Cells #1.md").write_text(CELLS, encoding="utf-8")
    pdf(at / "Unit 2" / "Leaves (final).pdf", ["Contents", LEAVES])
    slides(at / "Enzymes.pptx", ["Welcome", "An enzyme called brindase is slow below ten degrees and best at forty."])
    (at / "diagram.png").write_bytes(b"not really a picture")
    return at


def make(tmp_path, model=None, files=True, **k):
    """(the maker, its model, what was opened)."""
    model, opened = model or Model(), []
    index = Index([tmp_path / "Documents"])
    it = VaultMaker(model, path=tmp_path / "jobs.json", folder=tmp_path / "Jarvis" / "vaults", files=Files(index, opened.append, opened.append) if files else None, opener=opened.append,
                    library=Library(tmp_path / "index.db", [], own=tmp_path / "Jarvis" / "vaults"), **k)
    return it, model, opened


def done(it, seconds=30):
    end = time.time() + seconds
    while it.busy() and time.time() < end:
        time.sleep(0.01)
    assert not it.busy()
    return it.jobs[-1] if it.jobs else None


def print_of(folder: Path) -> dict:
    return {str(p.relative_to(folder)): (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(folder.rglob("*")) if p.is_file()}


def built(tmp_path, notes, **k):
    it, model, opened = make(tmp_path, **k)
    assert "Building your Biology vault" in it.handle("Hey Jarvis, build me a vault for biology from my bio notes folder, please.")
    assert done(it)["state"] == "done", it.jobs
    return it, model, opened, it.folder / "Biology"


# ---------- making one ----------
def test_a_vault_from_a_folder(tmp_path, notes):
    before = print_of(notes)
    it, model, _, vault = built(tmp_path, notes)
    assert print_of(notes) == before  # their files are as they were
    assert {p.name for p in vault.iterdir()} == {".obsidian", ".jarvis-vault.json", "Home.md", "_Vault Guide.md", "Topics", "Course Files", "Attachments", "My Work"}
    assert {p.stem for p in (vault / "Topics").iterdir()} == {"Cell membranes", "Respiration", "Photosynthesis", "Enzymes"}
    leaves = (vault / "Topics" / "Photosynthesis.md").read_text(encoding="utf-8")
    assert "([Leaves (final).pdf, page 2](../Course%20Files/Unit%202/Leaves%20%28final%29.pdf#page=2))" in leaves
    assert "([Enzymes.pptx, slide 2](../Course%20Files/Enzymes.pptx))" in (vault / "Topics" / "Enzymes.md").read_text(encoding="utf-8")
    for note in (vault / "Topics").iterdir():
        text = note.read_text(encoding="utf-8")
        assert "nowhere" not in text and "there isn't" not in text and "Astrology" not in text  # nothing without a source
        assert all(re.search(r"\(\[[^\]]+\]\([^)]+\)\)$", x) for x in text.split("## Key points")[1].split("## Where")[0].splitlines() if x.startswith("- "))
    home = (vault / "Home.md").read_text(encoding="utf-8")
    assert "- [[Topics/Enzymes|Enzymes]]: about enzymes" in home and "[Cells No.1.md](Course%20Files/Cells%20No.1.md)" in home
    said = it._tell(it.jobs[-1])
    assert "4 topics from 3 files" in said and "Not read" not in it.card["text"] and "1 other file of a kind" in it.card["text"]


def test_every_link_leads_somewhere(tmp_path, notes):
    from urllib.parse import unquote

    vault = built(tmp_path, notes)[3]
    n = 0
    for note in vault.rglob("*.md"):
        if "Course Files" in note.parts:
            continue
        text = note.read_text(encoding="utf-8")
        for to in re.findall(r"\]\(([^)]+)\)", text):
            assert (note.parent / unquote(to.split("#page=")[0])).is_file(), to
            n += 1
        for to in re.findall(r"\[\[([^\]|]+)", text):
            assert (vault / f"{to}.md").is_file(), to
            n += 1
    assert n > 12


def test_he_answers_from_it_straight_away(tmp_path, notes):
    it, *_ = built(tmp_path, notes)
    assert it.library.ready and it.library.vaults() == ["Biology"]
    found = it.library.search("what do my biology notes say about velladine")
    assert found and {p.title for p in found} & {"Photosynthesis", "Leaves (final)"} and found[0].vault == "Biology"


def test_the_sentence_as_it_may_be_said(tmp_path):
    it, *_ = make(tmp_path, files=False)
    asked = []
    it.make = lambda subject, src="", here=True: asked.append((subject_of(subject), src)) or "ok"
    for said, subject, src in [
        ("Build me a vault for biology", "Biology", ""), ("can you make me an obsidian vault for my chem class from my chem folder", "Chemistry", "my chem folder"),
        ("create a history vault", "History", ""), ("Build me a vault", "", ""), ("make a new vault called Guitar chords from this folder", "Guitar chords", "this folder"),
        (r"Build me a vault for Biology from C:\Users\sam\Documents\Bio notes", "Biology", r"C:\Users\sam\Documents\Bio notes"),
        ("turn my chemistry folder into a vault", "", "my chemistry folder"), ("Turn these files into an obsidian vault for physics", "Physics", "these files"),
        ("make obsidian notes for geography using these PDFs", "Geography", "these PDFs"), ("set up a vault about the French Revolution", "French Revolution", "")]:
        asked.clear()
        assert it.handle(said) == "ok" and asked == [(subject, src)], said


@pytest.mark.parametrize("said", ["open my physics vault", "take a note", "make a note in my physics vault", "add milk to my list", "what do my notes say about cells", "make a new folder in the vault",
                                  "hide the vaults", "close the vault", "build me a website", "make me a playlist for the gym", "yes", "done", "open it", "delete my physics vault", "update yourself",
                                  "add a note to my physics vault", "bring the vaults back", "how's it going", "what is a bank vault made of", "stop"])
def test_what_is_not_about_making_one(tmp_path, said):
    assert make(tmp_path)[0].handle(said) is None


def test_with_no_files_named_he_opens_a_folder_for_them(tmp_path, notes):
    it, _, opened = make(tmp_path)
    assert it.handle("Build me a vault") == "What is it for, sir? Give me a subject, such as biology."
    assert "say they're in" in it.handle("Biology")
    drop = it.folder / DROP / "Biology"
    assert opened == [str(drop)] and it.vaults() == []
    assert "nothing new in it" in it.handle("they're in")
    assert it.handle("go ahead", busy=True) is None
    it._dropping = ("Biology", time.time() + 60)
    shutil.copy(notes / "Cells #1.md", drop)
    assert "Building your Biology vault" in it.handle("okay, they're in")
    assert done(it)["state"] == "done" and (drop / "Cells #1.md").exists()
    assert "Copy your Biology files" in it.handle("update my biology vault")  # nothing there it hasn't had
    assert "at the computer" in it.handle("build me a vault for history", here=False)


def test_which_folder(tmp_path, notes):
    it, _, _ = make(tmp_path, selected=lambda: [str(notes)])
    assert it._find("my bio notes folder", True)[0] == [notes] and it._find("the folder called Bio Notes", True)[0] == [notes]
    assert it._find("this folder", True)[0] == [notes] and it._find("this folder", False)[0] == []
    assert it._find(str(notes), True)[0] == [notes] and it._find(f'"{notes}"; "{notes / "Enzymes.pptx"}"', True)[0] == [notes, notes / "Enzymes.pptx"]
    assert "nothing at" in it.handle(f"build me a vault for biology from {tmp_path / 'none'}")
    assert "couldn't find your knitting folder" in it.handle("build me a vault for knitting from my knitting folder")
    other = tmp_path / "Documents" / "School" / "Bio notes"
    other.mkdir(parents=True)
    assert "2 folders like that" in make(tmp_path)[0].handle("build me a vault for biology from my bio notes folder")
    assert it.jobs == []


# ---------- how much it takes ----------
def test_a_big_one_waits_for_a_yes(tmp_path, notes):
    it, model, _ = make(tmp_path, big=50, plan="ChatGPT")
    ask = "build me a vault for biology from my bio notes folder"
    said = it.handle(ask)
    assert "3 files" in said and "a lot of your ChatGPT plan" in said and said.endswith("Shall I go ahead?")
    assert "left it" in it.handle("no") and it.handle("yes") is None  # a yes to something else, by now
    it.handle(ask)
    assert it.handle("yes", busy=True) is None  # he has asked something else since
    it.handle(ask)
    assert it.decline() and it.handle("yes") is None and it.decline() is None
    assert not model.prompts and it.vaults() == [] and it.jobs == []
    it.handle(ask)
    assert "Building" in it.handle("yes, go ahead")
    assert done(it)["state"] == "done"


def test_a_plan_that_is_nearly_used_up(tmp_path, notes):
    it, *_ = make(tmp_path, used=lambda: 91.0, plan="Claude")
    assert it.handle("build me a vault for biology from my bio notes folder") == "91 percent of your Claude plan is used already, sir. Shall I build it anyway?"


def test_too_much_for_one_go(tmp_path, notes, monkeypatch):
    monkeypatch.setattr("jarvis.vault_maker.MOST_FILES", 2)
    assert "over 2 files" in make(tmp_path)[0].handle("build me a vault for biology from my bio notes folder")


# ---------- adding to one ----------
def test_what_the_user_changed_is_still_there(tmp_path, notes):
    it, model, _, vault = built(tmp_path, notes)
    note = vault / "Topics" / "Cell membranes.md"
    text = note.read_text(encoding="utf-8").replace("two layers of zorblipids", "TWO LAYERS (miss said to learn this)")
    text = text.replace("## Where", "## My own drawing\n\nIt looks like a sandwich.\n\n## Where")
    moved = vault / "My favourites" / "Membranes.md"  # renamed and moved, as Obsidian lets them
    moved.parent.mkdir()
    note.unlink()
    moved.write_bytes(text.replace("\n", "\r\n").encode())
    own = vault / "Topics" / "Osmosis.md"
    own.write_text("Mine.", encoding="utf-8")
    (vault / "Home.md").write_text((vault / "Home.md").read_text(encoding="utf-8") + "\nMy exam is in May.\n", encoding="utf-8")
    home = (vault / "Home.md").read_text(encoding="utf-8").splitlines()
    more = tmp_path / "Documents" / "More cells.txt"
    more.write_text("The membrane also has gates called ostrins, which open when the cell is thirsty.\n\nMitochondria are found next to the ostrins, all along the inside.", encoding="utf-8")
    was = {p: p.read_bytes() for p in vault.rglob("*.md")}
    asked = len(model.prompts)
    assert "Adding that to your Biology vault" in it.handle(f"add {more} to my bio vault")
    assert done(it)["state"] == "done"
    now = moved.read_bytes().decode()
    assert "\r\n" in now and "\n" not in now.replace("\r\n", "")
    for a, b in ((text.splitlines(), now.splitlines()), (home, (vault / "Home.md").read_text(encoding="utf-8").splitlines())):
        rest = iter(b)
        assert all(any(x == y for y in rest) for x in a if not x.startswith("**Related")), "a line of theirs is gone, or out of its place"
    assert "ostrins" in now and "(../Course%20Files/More%20cells.txt)" in now and now.index("ostrins") < now.index("My own drawing")
    assert not note.exists() and own.read_bytes() == b"Mine."
    assert (vault / "Topics" / "Enzymes.md").read_bytes() == was[vault / "Topics" / "Enzymes.md"]
    assert len(model.prompts) - asked == 2 and "zorblipids" not in model.prompts[asked]  # only what is new was read again
    assert "miss said to learn this" in model.prompts[asked + 1]  # and the note as it is now, so as not to repeat it
    assert "I've added to 1 topic" in it._tell(it.jobs[-1])


def test_the_same_files_again_change_nothing(tmp_path, notes):
    it, model, _, vault = built(tmp_path, notes)
    before, asked = print_of(vault), len(model.prompts)
    it.handle("add my bio notes folder to my biology vault")
    assert done(it)["state"] == "done" and len(model.prompts) == asked
    after = print_of(vault)
    assert {k: v[0] for k, v in after.items()} == {k: v[0] for k, v in before.items()}
    assert "nothing new" in it._tell(it.jobs[-1])


def test_a_note_of_the_users_with_the_same_name_is_left_alone(tmp_path, notes):
    it, _, _ = make(tmp_path)
    vault = Vault(it.folder / "Biology")
    vault.make(datetime(2026, 12, 24).date())
    mine = vault.folder / "Topics" / "Enzymes.md"
    mine.write_text("My own words.", encoding="utf-8")
    it.handle(f"add {notes / 'Enzymes.pptx'} to my biology vault")
    done(it)
    assert mine.read_text(encoding="utf-8") == "My own words." and "brindase" in (mine.parent / "Enzymes (2).md").read_text(encoding="utf-8")


def test_only_his_own_vaults_are_added_to(tmp_path, notes):
    it, *_ = make(tmp_path)
    it.library = SimpleNamespace(vaults=lambda: ["Physics"])
    assert "I only read your Physics vault" in it.handle(f"add {notes} to my physics vault") and it.jobs == []


# ---------- when it doesn't go to plan ----------
def test_the_limit_is_reached_and_it_goes_on_later(tmp_path, notes):
    it, model, _ = make(tmp_path)
    model.fail = [None, None, CodexError("limit", "limit")]
    it.handle("build me a vault for biology from my bio notes folder")
    end = time.time() + 20
    while not it.jobs[-1].get("put_off") and time.time() < end:
        time.sleep(0.01)
    assert it.jobs[-1]["state"] == "waiting" and it.library.vaults() == ["Biology"]
    said, it._late = [], lambda: False  # whatever the hour is here
    it.announce = lambda text, card=None: said.append(text)
    it.tell()
    assert "used up for now" in said[0] and "your Biology vault waits" in said[0]
    shutil.rmtree(notes)  # what it needs is in the vault by now
    again, model, _ = make(tmp_path)
    assert "Carrying on with your Biology vault" in again.handle("carry on with the biology vault")
    assert done(again)["state"] == "done" and len(model.prompts) == 3  # nothing is done twice
    assert len(list((again.folder / "Biology" / "Topics").iterdir())) == 4
    assert "4 topics from 3 files" in again._tell(again.jobs[-1])


def test_closed_halfway(tmp_path, notes):
    it, model, _ = make(tmp_path)
    model.before = lambda prompt: len(model.prompts) == 3 and it.close()
    it.handle("build me a vault for biology from my bio notes folder")
    end = time.time() + 20
    while it._worker and time.time() < end:
        time.sleep(0.01)
    assert it.jobs[-1]["state"] == "running"
    again, model, _ = make(tmp_path)
    again.resume()
    assert done(again)["state"] == "done" and len(list((again.folder / "Biology" / "Topics").iterdir())) == 4


def test_an_answer_that_makes_no_sense_gets_a_second_go(tmp_path, notes):
    it, model, _ = make(tmp_path)
    model.fail = ["Sorry, I can't.", None, '{"summary": ""}']
    it.handle("build me a vault for biology from my bio notes folder")
    assert done(it)["state"] == "done" and len(model.prompts) == 7


def test_stopped_and_taken_away(tmp_path, notes):
    it, model, _ = make(tmp_path)
    go = threading.Event()
    model.before = lambda prompt: go.wait(10)
    it.handle("build me a vault for biology from my bio notes folder")
    assert "I'm on your Biology vault" in it.handle("how's my vault coming along?")
    assert "I've stopped" in it.handle("stop building the vault")
    go.set()
    done(it)
    assert it.jobs[-1]["state"] == "stopped" and not list(it.folder.glob("Biology/Topics/*"))
    assert "Carrying on" in it.handle("carry on with the biology vault")
    model.before = lambda prompt: shutil.rmtree(it.folder / "Biology", ignore_errors=True)
    done(it)
    assert it.jobs[-1]["why"] == "gone" and not (it.folder / "Biology").exists()


def test_files_that_cannot_be_read(tmp_path):
    at = tmp_path / "Documents" / "Bio"
    at.mkdir(parents=True)
    pdf(at / "Scan.pdf", ["", ""])
    (at / "Broken.docx").write_bytes(b"not a Word file")
    (at / "Cells.md").write_text(CELLS, encoding="utf-8")
    it, *_ = make(tmp_path)
    it.handle("build me a vault for biology from my bio folder")
    assert done(it)["bad"] == ["Broken.docx", "Scan.pdf"]
    home = (it.folder / "Biology" / "Home.md").read_text(encoding="utf-8")
    assert "[Scan.pdf](Course%20Files/Scan.pdf): it is pictures of pages" in home and "Broken.docx): it is damaged" in home
    assert "couldn't read 2 of the files" in it._tell(it.jobs[-1])
    (at / "Cells.md").unlink()
    assert "scans" in make(tmp_path)[0].handle("build me a vault for scans from my bio folder")


def test_he_never_deletes_one(tmp_path, notes):
    it, _, _, vault = built(tmp_path, notes)
    assert "I never delete a vault" in it.handle("delete my biology vault") and vault.is_dir()
    import jarvis.vault_files
    import jarvis.vault_maker

    for module in (jarvis.vault_files, jarvis.vault_maker):
        assert not re.search(r"\b(?:rmtree|unlink|rmdir|os\.remove)\b", Path(module.__file__).read_text(encoding="utf-8"))


def test_opening_it_without_obsidian_and_with(tmp_path, notes):
    it, _, opened, vault = built(tmp_path, notes)
    it._tell(it.jobs[-1])
    assert "open folder as vault" in it.handle("open it") and opened == [str(vault)]
    assert it.handle("what vaults do I have?") == "I've made you 1 vault, sir: Biology."
    it.known = lambda folder: True
    assert it.handle("open my biology vault") is None  # Obsidian's to open


# ---------- the pieces ----------
def test_nothing_the_files_say_can_run_or_load():
    said = _tidy_text('- Look ![x](http://evil.example/a.png?q=1) and [here](http://evil.example)\n<img src=x onerror=y> [[Home|this]]')
    assert said == "Look x and here ‹img src=x onerror=y> this"


def test_adding_to_a_note_only_ever_adds():
    was = "# T\n\nIntro\n\n## A\n\n- one\n\n```\n## Not a heading\n```\n\n## B\nwords\n\n\n## Files\n- f\n"
    now = add(add(add(was, "a", ["- two", "- one"]), "New", ["- three"], before="Files"), "B", ["- four"])
    rest = iter(now.split("\n"))
    assert all(any(x == y for y in rest) for x in was.split("\n"))
    assert now.index("## Not a heading") < now.index("- two") < now.index("## B") < now.index("- four") < now.index("- three") < now.index("## Files") and now.count("- one") == 1
    assert add(was, "A", ["- one"]) == was and add("", "A", ["- x"]).strip() == add("## A", "A", ["- x"]) == "## A\n\n- x"


def test_names_links_and_numbers():
    assert clean_name('CON') == "CON file" and clean_name('a/b: "c" #2?.') == "a b c No.2" and clean_name("..") == ""
    assert link("Course Files/50% (a) [b].pdf", at="page 3") == "[50% (a) (b).pdf, page 3](Course%20Files/50%25%20%28a%29%20[b].pdf#page=3)"
    assert _numbers(["1-3", "7", "5 to 6", "x", "90-200", "0"], 8) == [1, 2, 3, 7, 5, 6]
    assert subject_of("my chem class") == "Chemistry" and subject_of("the French Revolution") == "French Revolution" and subject_of("this") == "" and subject_of("../../etc") == "Etc"


def test_his_own_vaults_are_not_given_to_him_again(tmp_path):
    own = tmp_path / "vaults"
    (own / "Biology").mkdir(parents=True)
    (own / "Biology" / "x.md").write_text("words", encoding="utf-8")
    (tmp_path / "mine.txt").write_text("words", encoding="utf-8")
    assert [p.name for p, _ in gather([tmp_path], own, 10)[0]] == ["mine.txt"]


def test_one_file_that_kills_the_reader_does_not_lose_the_others():
    def run(cmd, input, **k):  # it dies on b
        out = b""
        for p in json.loads(input):
            if p == "b":
                break
            out += json.dumps({"path": p, "words": 1}).encode() + b"\n"
        return SimpleNamespace(stdout=out)
    assert read_apart(["a", "b", "c"], look=True, run=run) == {"a": {"words": 1}, "b": {"why": "damaged"}, "c": {"words": 1}}


def test_the_topics_a_note_can_lead_to_are_the_ones_there_are(tmp_path, notes):
    shapes = []

    class Watched(Model):
        def __call__(self, prompt, output_schema=None):
            shapes.append(output_schema["properties"].get("related"))
            return super().__call__(prompt, output_schema)

    _, _, _, vault = built(tmp_path, notes, model=Watched())
    written = [s for s in shapes if s]
    titles = {p.stem for p in (vault / "Topics").glob("*.md")}
    assert len(written) == len(titles) and all(set(s["items"]["enum"]) < titles and len(s["items"]["enum"]) == len(titles) - 1 and s["minItems"] == 1 for s in written)
