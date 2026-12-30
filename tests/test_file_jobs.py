"""Jobs on the user's files: what is asked for, what comes of it, and that their own files stay as they are."""
import io
import os
import time
import types
import zipfile
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

import live_tasks
from jarvis import file_io, file_work
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, Plan
from jarvis.deeds_kept import HOW, flipped
from jarvis.file_jobs import FileJobs, move, run_work, understand
from jarvis.files import Files, Index

pdfium = pytest.importorskip("pypdfium2")


class Front:
    """The folder window in front, with these selected. folder_window=False: a document is open instead."""
    def __init__(self, *paths, folder="", folder_window=True):
        self.paths, self.where, self.window = [str(p) for p in paths], str(folder), folder_window

    def look(self, *, sending=False):
        return ("files", self.paths) if self.paths else ("", None)

    def folder(self):
        return self.where

    def _window(self):
        return types.SimpleNamespace(id=1, exe="explorer.exe" if self.window else "WINWORD.EXE")

    def _selected(self, w):
        return self.paths


def stand_in(brain, folder: Path):
    folder.mkdir()
    photos = [photo(folder / f"IMG_{n}.jpg", (40, 30)) for n in (1, 2)]
    for n in (1, 2):
        (folder / f"Notes {n}.pdf").write_bytes(b"%PDF")
    index = Index([folder])
    jobs = FileJobs(Files(index, brain.actions.pc._start if hasattr(brain.actions.pc, "_start") else None, None), Front(*photos, folder=folder), lambda p: None,
                    work=lambda job, wait: (Path(job["to"]).write_bytes(b"x"), {"pages": 2, "size": 1})[1])
    brain.file_jobs = brain.actions.file_jobs = jobs
    jobs.deeds = brain.deeds


def photo(path: Path, size=(1200, 900), noise=False, at: str = "", **more) -> Path:
    im = Image.effect_noise(size, 60).convert("RGB") if noise else Image.linear_gradient("L").resize(size).convert("RGB")
    if at:
        exif = Image.Exif()
        exif[0x0132] = at
        more["exif"] = exif
    im.save(path, quality=95, **more) if path.suffix == ".jpg" else im.save(path, **more)
    return path


def pdf(path: Path, pages=1, size=(300, 400)) -> Path:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(*size)
    doc.save(str(path))
    return path


def count(path) -> int:
    doc = pdfium.PdfDocument(str(path))
    n = len(doc)
    doc.close()
    return n


@pytest.fixture
def here(tmp_path):
    folder = tmp_path / "Petra"
    folder.mkdir()
    return folder


def in_process(job, wait):
    """file_work without starting a program for it."""
    import json
    import sys

    out = io.BytesIO()
    was = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = types.SimpleNamespace(buffer=io.BytesIO(json.dumps(job).encode())), types.SimpleNamespace(buffer=out, flush=lambda: None)
    try:
        file_work.main()
    finally:
        sys.stdin, sys.stdout = was
    return json.loads(out.getvalue().splitlines()[-1])


@pytest.fixture
def jarvis(tmp_path, here):
    (tmp_path / "brain").mkdir()
    brain, _ = live_tasks.make(tmp_path / "brain", "claude", ask=lambda *a, **k: pytest.fail("no model is needed"))
    opened = []
    files = Files(Index([here]), opened.append, opened.append)
    brain.files = brain.actions.files = files
    brain.file_jobs = brain.actions.file_jobs = FileJobs(files, Front(), opened.append, work=in_process)
    brain.file_jobs.deeds = brain.deeds
    brain.opened = opened
    return brain


def pick(brain, *paths, **k):
    brain.file_jobs._front = Front(*paths, **k)


def say(brain, text):
    reply = brain.instant(text)
    if reply:
        return reply.text
    d = brain.local_route(text)
    assert d and d.route == "pc", (text, d)
    return brain.answer(text, d).text


def names(folder):
    return sorted(p.name for p in folder.iterdir())


# ---------- what is asked for ----------
@pytest.mark.parametrize("said,files,how,to", [
    ("Turn these into one PDF", "these", "join", ""),
    ("Hey Jarvis, can you turn these photos into a PDF please", "these photos", "join", ""),
    ("join these PDFs", "these PDFs", "join", ""),
    ("merge these files together and call it Chemistry notes", "these files", "join", "Chemistry notes"),
    ("combine all of these pictures into a single PDF in date order", "all of these pictures", "join by date", ""),
    ("put these into one pdf called physics lab", "these", "join", "Physics lab"),
    ("make one PDF out of these scans", "these scans", "join", ""),
    ("turn everything in this folder into one PDF", "everything in this folder", "join", ""),
    ("join my chemistry notes and my physics notes into one PDF", "my chemistry notes and my physics notes", "join", ""),
    ("join my last two PDFs", "my last two PDFs", "join", ""),
    ("make this a PDF", "this", "pdf", ""),
    ("convert this Word document to PDF", "this Word document", "pdf", ""),
    ("turn each of these into a PDF", "each of these", "pdf", ""),
    ("join these and call it notes", "these", "join", "Notes"),
    ("turn these into PDFs", "these", "pdf", ""),
    ("save this as a PDF", "this", "pdf", ""),
    ("make this small enough to email", "this", "shrink to 10 MB", ""),
    ("make this PDF small enough to send", "this PDF", "shrink to 10 MB", ""),
    ("make this video small enough for Discord", "this video", "shrink to 10 MB", ""),
    ("shrink this so I can email it", "this", "shrink to 10 MB", ""),
    ("compress this video for WhatsApp", "this video", "shrink to 16 MB", ""),
    ("get this file under 5 megabytes", "this file", "shrink to 5 MB", ""),
    ("make this PDF smaller than 500 KB", "this PDF", "shrink to 0.5 MB", ""),
    ("shrink these photos", "these photos", "shrink", ""),
    ("make this PDF smaller", "this PDF", "shrink", ""),
    ("reduce the file size of this presentation", "this presentation", "shrink", ""),
    ("shrink my chemistry booklet PDF", "my chemistry booklet PDF", "shrink", ""),
    ("rename these to Petra trip", "these", "name", "Petra trip"),
    ("Rename this file to Physics IA final.pdf", "this file", "name", "Physics IA final"),
    ("rename the selected files to lab underscore data", "the selected files", "name", "Lab_data"),
    ("call these photos Wadi Rum", "these photos", "name", "Wadi Rum"),
    ("rename these by date", "these", "by date", ""),
    ("rename these photos by when they were taken", "these photos", "by date", ""),
    ("number these files", "these files", "number", ""),
    ("add draft to the end of these names", "these", "end", "draft"),
    ("put Mohammed at the start of the names of these files", "these files", "start", "Mohammed"),
    ("remove copy from these file names", "these", "drop", "copy"),
    ("replace IMG with Petra in the file names", "these", "swap", "IMG -> Petra"),
])
def test_what_is_asked_for(said, files, how, to):
    a, sure = understand(said)
    assert (a.target, a.text, a.to) == (files, how, to)


@pytest.mark.parametrize("said", [
    "rename my gym playlist to leg day", "rename the group chat to padel boys", "call this number", "call Omar", "combine Omar and Sara", "make the text smaller",
    "turn these into one PDF and email it to Omar", "make it quieter", "make this shorter", "put this on my calendar", "turn this off", "turn this into a poem",
    "join the call", "join my meeting", "remove the red eye from this photo", "rename my dentist event to checkup", "make a playlist", "reduce the volume", "save this",
    "make this more formal", "how do I join PDFs", "add milk to the end of my list", "take the date out of this sentence", "turn this into Arabic", "number one", "put on some music",
    "make the window smaller", "make a new version of my physics IA", "open my latest PDF", "get this to Omar", "make this 10 percent smaller", "send this PDF to my Mac"])
def test_what_is_left_to_others(said):
    assert understand(said) is None


def test_bare_words_need_files_selected(jarvis, here):
    assert jarvis.file_jobs.understand("make this smaller") is None
    pick(jarvis, photo(here / "a.jpg"))
    assert jarvis.file_jobs.understand("make this smaller").text == "shrink"
    pick(jarvis, here / "a.jpg", folder_window=False)
    assert jarvis.file_jobs.understand("make this smaller") is None


# ---------- one PDF ----------
def test_photos_and_pdfs_become_one_in_the_order_of_their_names(jarvis, here):
    pick(jarvis, photo(here / "Petra 10.jpg", (900, 1200)), pdf(here / "Petra 2.pdf", 2), photo(here / "Petra 1.png", (1200, 900)))
    said = say(jarvis, "Turn these into one PDF")
    assert said == "Done, sir. All 3 are in one PDF of 4 pages, called Petra, in the Petra folder, in " + here.parent.name + "."
    doc = pdfium.PdfDocument(str(here / "Petra.pdf"))
    sizes = [tuple(round(x) for x in page.get_size()) for page in doc]
    doc.close()
    assert sizes == [(842, 632), (300, 400), (300, 400), (632, 842)]
    assert names(here) == ["Petra 1.png", "Petra 10.jpg", "Petra 2.pdf", "Petra.pdf"]
    assert say(jarvis, "undo that").startswith("Undone, sir. That file is out of the way")
    assert "Petra.pdf" not in names(here) and len(names(here)) == 3


def test_open_it_is_what_he_just_made(jarvis, here):
    pick(jarvis, pdf(here / "a.pdf"), pdf(here / "b.pdf"))
    say(jarvis, "join these PDFs")
    assert say(jarvis, "open it") == "Opening a joined." and jarvis.opened == [str(here / "a (joined).pdf")]
    assert say(jarvis, "join these PDFs and open it").endswith("Opening a joined 2.")


def test_a_name_that_is_taken_is_never_gone_over(jarvis, here):
    a, b, mine = pdf(here / "a.pdf"), pdf(here / "b.pdf"), here / "Notes.pdf"
    mine.write_text("mine")
    pick(jarvis, a, b)
    say(jarvis, "join these and call it notes")
    assert mine.read_text() == "mine" and count(here / "Notes (2).pdf") == 2


def test_what_was_filled_in_on_a_form_stays(here):
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, TextStringObject

    w = pypdf.PdfWriter()
    page = w.add_blank_page(200, 200)
    look = DecodedStreamObject()
    look.set_data(b"0 0 0 rg 0 0 100 50 re f")
    look.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"), NameObject("/BBox"): ArrayObject(map(FloatObject, (0, 0, 100, 50)))})
    field = w._add_object(DictionaryObject({NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"), NameObject("/FT"): NameObject("/Tx"), NameObject("/F"): FloatObject(4),
                                            NameObject("/T"): TextStringObject("name"), NameObject("/V"): TextStringObject("x"), NameObject("/Rect"): ArrayObject(map(FloatObject, (20, 20, 120, 70))),
                                            NameObject("/AP"): DictionaryObject({NameObject("/N"): w._add_object(look)})}))
    page[NameObject("/Annots")] = ArrayObject([field])
    w._root_object[NameObject("/AcroForm")] = w._add_object(DictionaryObject({NameObject("/Fields"): ArrayObject([field])}))
    w.write(str(here / "form.pdf"))
    file_work.join([here / "form.pdf", pdf(here / "b.pdf")], here / "out.pdf")
    doc = pdfium.PdfDocument(str(here / "out.pdf"))
    assert doc[0].render().to_pil().convert("L").getpixel((50, 150)) < 40
    doc.close()


def test_a_page_for_each_and_what_cannot_be_done(jarvis, here):
    a, b = photo(here / "a.jpg"), photo(here / "b.jpg")
    pick(jarvis, a, b)
    assert say(jarvis, "turn each of these into a PDF").startswith("Done, sir. 2 PDFs, each beside its original")
    assert {"a.pdf", "b.pdf"} <= set(names(here))
    (here / "song.mp3").write_bytes(b"x")
    pick(jarvis, a, here / "song.mp3")
    assert "song.mp3 is something else" in say(jarvis, "turn these into one PDF")
    pick(jarvis, here / "a.pdf")
    assert say(jarvis, "make this a PDF").endswith("That's already a PDF.")
    pick(jarvis)
    assert "Select them in their folder" in say(jarvis, "turn these into one PDF")


def test_damaged_and_locked_files_leave_nothing_behind(jarvis, here):
    pypdf = pytest.importorskip("pypdf")
    good, bad = pdf(here / "a.pdf"), here / "b.pdf"
    bad.write_bytes(b"not one at all")
    pick(jarvis, good, bad)
    assert "couldn't open b.pdf" in say(jarvis, "join these PDFs")
    w = pypdf.PdfWriter()
    w.add_blank_page(100, 100)
    w.encrypt("secret", algorithm="RC4-128")
    w.write(str(bad))
    assert "b.pdf has a password" in say(jarvis, "join these PDFs")
    assert names(here) == ["a.pdf", "b.pdf"]


def test_a_word_document_and_changes_not_saved_yet(jarvis, here, monkeypatch):
    (here / "Essay.docx").write_bytes(b"x")
    monkeypatch.setattr(file_work, "office_pdf", lambda src, dst, slides: pdf(dst, 3))
    jarvis.file_jobs.unsaved = lambda path: path.endswith("Essay.docx")
    pick(jarvis, here / "Essay.docx", folder_window=False)
    said = say(jarvis, "make this a PDF")
    assert "3 pages" in said and said.endswith("You have changes in Essay that aren't saved, so they're not in it.")
    assert count(here / "Essay.pdf") == 3


def test_files_by_what_they_are_called(jarvis, here):
    for i, n in enumerate(("Chemistry notes", "Physics notes", "Economics notes")):
        os.utime(pdf(here / f"{n}.pdf"), (time.time() - 1000 * i,) * 2)
    assert "All 2 are in one PDF" in say(jarvis, "join my chemistry notes PDF and my physics notes PDF into one PDF called Science")
    assert count(here / "Science.pdf") == 2
    (here / "Science.pdf").unlink()
    jarvis.files.index.files(fresh=True)
    assert "in one PDF of 2 pages" in say(jarvis, "join my last two PDFs")
    assert "Select the files" in say(jarvis, "rename all my PDFs to homework")


def test_everything_in_the_folder_in_front(jarvis, here):
    photo(here / "a.jpg"), photo(here / "b.jpg"), pdf(here / "c.pdf")
    pick(jarvis, folder=here)
    assert "All 3" in say(jarvis, "turn everything in this folder into one PDF")
    assert "All 2" in say(jarvis, "turn all the photos in this folder into one PDF")


# ---------- smaller ----------
def scan(path: Path, pages=2) -> Path:
    ims = [Image.effect_noise((1700, 2200), 40).convert("RGB") for _ in range(pages)]
    ims[0].save(path, "PDF", save_all=True, append_images=ims[1:], resolution=200, quality=95)
    return path


def test_a_heavy_pdf_gets_smaller_and_looks_the_same(jarvis, here):
    src = scan(here / "Lab.pdf")
    was = src.read_bytes()
    pick(jarvis, src)
    said = say(jarvis, "make this PDF smaller")
    new = here / "Lab (smaller).pdf"
    assert said.startswith("Done, sir. It went from ") and new.stat().st_size < 0.7 * len(was) and src.read_bytes() == was
    assert count(new) == 2
    assert say(jarvis, "undo that").startswith("Undone") and not new.exists()


def test_see_through_pictures_are_left_as_they_are(here):
    im = Image.effect_noise((900, 900), 60).convert("RGBA")
    im.putalpha(Image.linear_gradient("L").resize((900, 900)))
    im.save(here / "a.pdf", resolution=200)
    file_work.shrink(here / "a.pdf", here / "b.pdf", 1000)
    a, b = (pdfium.PdfDocument(str(here / n)) for n in ("a.pdf", "b.pdf"))
    assert not file_work._differs(a[0], b[0])
    a.close(), b.close()


def test_a_size_that_was_asked_for(jarvis, here):
    src = photo(here / "big.jpg", (3000, 2000), noise=True)
    pick(jarvis, src)
    assert "It went from" in say(jarvis, "get this photo under 1 megabyte")
    assert (here / "big (smaller).jpg").stat().st_size <= 1_000_000
    pick(jarvis, here / "big (smaller).jpg")
    assert "only" in say(jarvis, "make this small enough to email") and len(names(here)) == 2
    pick(jarvis, src)
    assert "as small as I can get it" in say(jarvis, "get this photo under 20 KB")


def test_word_files_keep_all_but_the_weight_of_their_pictures(here):
    heavy = photo(here / "p.jpg", (3000, 2000), noise=True).read_bytes()
    with zipfile.ZipFile(here / "a.docx", "w") as z:
        z.writestr("word/document.xml", "<w>text</w>")
        z.writestr("word/media/image1.jpg", heavy)
    file_work.shrink(here / "a.docx", here / "b.docx")
    with zipfile.ZipFile(here / "b.docx") as z:
        assert z.namelist() == ["word/document.xml", "word/media/image1.jpg"] and z.read("word/document.xml") == b"<w>text</w>"
        assert len(z.read("word/media/image1.jpg")) < 0.5 * len(heavy) and Image.open(io.BytesIO(z.read("word/media/image1.jpg"))).width == 1920


def test_a_video_is_done_in_the_background_and_told(jarvis, here):
    pytest.importorskip("av")
    import threading

    src, told, done = here / "match.mp4", [], threading.Event()
    make_video(src)
    pick(jarvis, src)
    jarvis.file_jobs.work = run_work
    jarvis.file_jobs.announce = lambda text: (told.append(text), done.set())
    assert "I'll tell you when it's done" in say(jarvis, "shrink this video")
    assert done.wait(50) and told[0].startswith("Done, sir. It went from"), told
    assert (here / "match (smaller).mp4").stat().st_size < src.stat().st_size
    assert say(jarvis, "undo the smaller copy") and not (here / "match (smaller).mp4").exists()


def make_video(path: Path):
    import av

    with av.open(str(path), "w") as out:
        v = out.add_stream("libx264", rate=10, options={"preset": "ultrafast", "crf": "10"})
        v.width, v.height, v.pix_fmt = 320, 240, "yuv420p"
        for _ in range(40):
            out.mux(v.encode(av.VideoFrame.from_image(Image.effect_noise((320, 240), 90).convert("RGB"))))
        out.mux(v.encode())


# ---------- names ----------
def test_photos_are_numbered_in_the_order_they_were_taken_and_undone(jarvis, here):
    pick(jarvis, photo(here / "a.jpg", at="2026:12:20 18:00:00"), photo(here / "b.jpg", at="2026:12:20 09:00:00"))
    assert say(jarvis, "Rename these to Petra trip").startswith("Done, sir. 2 files renamed, from Petra trip 1 to Petra trip 2.")
    assert names(here) == ["Petra trip 1.jpg", "Petra trip 2.jpg"] and Image.open(here / "Petra trip 1.jpg").getexif()[0x0132].endswith("09:00:00")
    assert say(jarvis, "undo that") == "Undone, sir. They have their old names back."
    assert names(here) == ["a.jpg", "b.jpg"]
    say(jarvis, "put it back")
    assert names(here) == ["Petra trip 1.jpg", "Petra trip 2.jpg"]


@pytest.mark.parametrize("said,after", [
    ("rename this to final version.docx", ["Final version.txt"]), ("add draft to the end of these names", ["IMG_1 copy draft.txt"]), ("put Mohammed at the start of these names", ["Mohammed IMG_1 copy.txt"]),
    ("remove copy from these file names", ["IMG_1.txt"]), ("replace img with Petra in these names", ["Petra_1 copy.txt"]), ("number these files", ["1 IMG_1 copy.txt"]), ("rename these by date", ["2026-12-20 14.30.txt"])])
def test_other_names(jarvis, here, said, after):
    f = here / "IMG_1 copy.txt"
    f.write_text("x")
    os.utime(f, (datetime(2026, 12, 20, 14, 30).timestamp(),) * 2)
    pick(jarvis, f)
    say(jarvis, said)
    assert names(here) == after
    say(jarvis, "undo that")
    assert names(here) == ["IMG_1 copy.txt"]


def test_no_other_file_is_ever_gone_over(jarvis, here):
    for n in ("a.txt", "b.txt", "Petra 2.txt"):
        (here / n).write_text(n)
    pick(jarvis, here / "a.txt", here / "b.txt")
    assert "already another file called Petra 2.txt" in say(jarvis, "rename these files to Petra")
    assert {p.name: p.read_text() for p in here.iterdir()} == {n: n for n in ("a.txt", "b.txt", "Petra 2.txt")}


def test_names_that_change_places_and_a_failure_half_way(here, monkeypatch):
    a, b = here / "1.txt", here / "2.txt"
    a.write_text("a"), b.write_text("b")
    move([(a, b), (b, a)])
    assert (a.read_text(), b.read_text()) == ("b", "a")
    real, calls = os.rename, []

    def fails(x, y):
        calls.append(x)
        if len(calls) == 4:
            raise PermissionError(13, "in use", str(x))
        real(x, y)
    monkeypatch.setattr(os, "rename", fails)
    monkeypatch.setattr(file_io, "claim", fails)
    with pytest.raises(ActionError, match="couldn't rename 2.txt"):
        move([(a, here / "x.txt"), (b, here / "y.txt")])
    assert names(here) == ["1.txt", "2.txt"] and a.read_text() == "b"


def test_only_the_capitals_of_a_name_change_on_a_mac(here, monkeypatch):
    """Its disk takes "petra.txt" and "Petra.txt" for the same file, which this one doesn't."""
    a, b, there, stat = here / "petra.txt", here / "Petra.txt", os.path.lexists, os.lstat
    a.write_text("a")
    here_now = lambda p: next((q for q in here.iterdir() if q.name.lower() == Path(p).name.lower()), Path(p))
    monkeypatch.setattr(os.path, "lexists", lambda p: there(here_now(p)))
    monkeypatch.setattr(os, "lstat", lambda p, **kw: stat(here_now(p), **kw))
    move([(a, b)])
    assert [p.name for p in here.iterdir()] == ["Petra.txt"] and b.read_text() == "a"


def test_a_photo_with_more_pixels_than_pillow_likes(jarvis, here, monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)  # a phone's 200 megapixels are over the real one
    pick(jarvis, photo(here / "a.jpg"), photo(here / "b.jpg"))
    assert "2 files renamed" in say(jarvis, "rename these to Petra trip")
    assert names(here) == ["Petra trip 1.jpg", "Petra trip 2.jpg"]


def test_two_of_the_same_name_are_undone_and_brought_back(jarvis, here):
    for n, size in (("Rome", (40, 30)), ("Petra", (30, 40))):
        (here / n).mkdir()
        photo(here / n / "1.jpg", size)
    pick(jarvis, here / "Rome" / "1.jpg", here / "Petra" / "1.jpg")
    say(jarvis, "turn each of these into a PDF")
    was = [(here / n / "1.pdf").read_bytes() for n in ("Rome", "Petra")]
    assert say(jarvis, "undo that").startswith("Undone") and not (here / "Rome" / "1.pdf").exists()
    say(jarvis, "put it back")
    assert [(here / n / "1.pdf").read_bytes() for n in ("Rome", "Petra")] == was


def test_undo_leaves_out_what_has_gone_and_never_goes_over_a_file(jarvis, here):
    for n in "ab":
        (here / f"{n}.txt").write_text(n)
    pick(jarvis, here / "a.txt", here / "b.txt")
    say(jarvis, "rename these files to x")
    (here / "X 1.txt").unlink()
    how = next(d.how for d in jarvis.deeds.items if d.how and d.how["do"] == "renamed")
    assert flipped(flipped(how)) == how
    (here / "b.txt").write_text("new")
    with pytest.raises(ActionError, match="already another"):
        HOW["renamed"](jarvis, how)
    (here / "b.txt").unlink()
    assert "1 have" in say(jarvis, "undo that") and names(here) == ["b.txt"]


def test_vault_notes_and_programs_keep_their_names(jarvis, here):
    (here / "tool.exe").write_bytes(b"x")
    pick(jarvis, here / "tool.exe")
    assert "belongs to a program" in say(jarvis, "rename this file to game")
    (here / ".obsidian").mkdir()
    (here / "Bonding.md").write_text("x")
    pick(jarvis, here / "Bonding.md")
    assert "vaults" in say(jarvis, "rename this file to bonds") and (here / "Bonding.md").exists()


# ---------- the planner, and the real program ----------
def test_a_plan_can_use_it_and_nonsense_is_refused(jarvis, here):
    pick(jarvis, pdf(here / "a.pdf"), pdf(here / "b.pdf"))
    assert "in one PDF" in jarvis.actions.run(Plan(actions=[Action("file_job", "these", "join", "Notes")]))
    assert "I can join files" in jarvis.actions.run(Plan(actions=[Action("file_job", "these", "delete")]))
    assert "- file_job:" in jarvis._plan_prompt("turn these into one PDF and email it to Omar")


def test_the_program_of_its_own(here):
    a, b = pdf(here / "a.pdf"), pdf(here / "ب.pdf")
    assert run_work({"job": "join", "files": [str(a), str(b)], "to": str(here / "out.pdf")}, 60)["pages"] == 2
    assert "damaged" in run_work({"job": "shrink", "files": [str((here / "c.pdf", (here / "c.pdf").write_bytes(b"x"))[0])], "to": str(here / "d.pdf")}, 60)["error"]
    assert names(here) == ["a.pdf", "c.pdf", "out.pdf", "ب.pdf"]


def test_office_is_not_started_while_ctrl_is_held():
    from jarvis.file_work import _until_ctrl_is_up

    held = [True, True, False]
    _until_ctrl_is_up(lambda: held.pop(0))
    assert not held
    _until_ctrl_is_up(lambda: True, most=0)  # it doesn't wait for ever


def test_batch_rename_keeps_an_interrupted_staging_file(here):
    source = here / "Garden.txt"
    destination = here / "Notes.txt"
    earlier = here / f".jarvis {os.getpid()} 0.txt"
    earlier.write_bytes(b"previous session")
    source.write_bytes(b"this session")
    move([(source, destination)])
    assert earlier.read_bytes() == b"previous session"
    assert destination.read_bytes() == b"this session" and not source.exists()


def test_batch_rename_rollback_never_replaces_a_new_arrival(here, monkeypatch, capsys):
    first, second = here / "Garden.txt", here / "Private.txt"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    real = os.rename

    def fail(a, b):
        if b == here / "second.txt":
            second.write_bytes(b"another program")
            raise PermissionError(13, "in use", str(a))
        real(a, b)

    monkeypatch.setattr(os, "rename", fail)
    monkeypatch.setattr(file_io, "claim", fail)
    with pytest.raises(ActionError):
        move([(first, here / "first.txt"), (second, here / "second.txt")])
    assert second.read_bytes() == b"another program"
    assert sorted(p.read_bytes() for p in here.iterdir()) == [b"another program", b"one", b"two"]
    assert second.name not in capsys.readouterr().out
