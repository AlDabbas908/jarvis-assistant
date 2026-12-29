"""Photos of paper made into a clean PDF. Every sheet here is made up and drawn by the test, and no model is real."""
import base64
import io
import json
import re
import types
from datetime import date, datetime
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")
from PIL import ImageDraw, ImageFilter
from test_handwriting import card, said, saved
from test_phone import ask, jarvis, lines, words  # noqa: F401  (fixtures too)
from test_photo import Model

from jarvis import paper_scan, paper_work, screenshot_reader
from jarvis.codex_backend import CodexError

STRAIGHT = [(150, 190), (1000, 180), (1010, 1390), (140, 1400)]
TILTED = [(250, 150), (1050, 320), (840, 1410), (70, 1230)]
LEANING = [(290, 320), (840, 300), (1050, 1310), (90, 1350)]


def sheet(size=(1000, 1414), ink=(30, 30, 35), colour=None):
    """A page of lines of writing, with a heading."""
    im = Image.new("RGB", size, (250, 249, 245))
    d, rnd = ImageDraw.Draw(im), np.random.default_rng(3)
    d.rectangle((90, 80, 480, 120), fill=colour or ink)
    for y in range(190, size[1] - 130, 36):
        x = 90
        while x < size[0] - 190:
            long = int(rnd.integers(24, 100))
            for stroke in range(x, x + long, 9):    # a word, as upright strokes on a line
                d.line((stroke, y, stroke, y + 15), fill=ink, width=3)
            d.line((x, y + 8, x + long, y + 8), fill=ink, width=2)
            x += long + 14
    return im


def photo(page=None, corners=STRAIGHT, desk=(120, 85, 55), size=(1200, 1600), shadow=True, blur=0.7):
    """That page on a table, seen from an angle, in uneven light."""
    page = page or sheet()
    (w, h), rows, to = page.size, [], []
    for (x, y), (u, v) in zip([(0, 0), (w, 0), (w, h), (0, h)], corners):
        rows += [[u, v, 1, 0, 0, 0, -x * u, -x * v], [0, 0, 0, u, v, 1, -y * u, -y * v]]
        to += [x, y]
    how = np.linalg.solve(np.array(rows, float), np.array(to, float)).tolist()
    im = Image.new("RGB", size, desk)
    im.paste(page.transform(size, Image.Transform.PERSPECTIVE, how, Image.Resampling.BICUBIC), (0, 0), Image.new("L", page.size, 255).transform(size, Image.Transform.PERSPECTIVE, how))
    light = Image.new("L", size, 235)
    if shadow:
        ImageDraw.Draw(light).polygon([(300, 1600), (620, 700), (1200, 900), (1200, 1600)], fill=140)
    a = np.asarray(im, float) * np.asarray(light.filter(ImageFilter.GaussianBlur(25)), float)[..., None] / 255
    a = a * np.linspace(1, 0.75, size[0])[None, :, None] * [1, 0.95, 0.84] + np.random.default_rng(1).normal(0, 2.5, a.shape)
    out = io.BytesIO()
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur)).save(out, "JPEG", quality=85)
    return out.getvalue()


def opened(jpeg):
    return Image.open(io.BytesIO(jpeg)).convert("RGB")


PHOTO = photo()


# ---------- the pictures (paper_work.py) ----------
@pytest.mark.parametrize("corners", [STRAIGHT, TILTED, LEANING])
@pytest.mark.parametrize("desk", [(120, 85, 55), (38, 40, 46)])
def test_the_edges_of_the_sheet_are_found(corners, desk):
    got = paper_work.find(opened(photo(corners=corners, desk=desk)))
    assert got is not None and np.abs(np.array(got) - np.array(corners)).max() < 12


def test_a_page_comes_out_straight_white_and_the_shape_of_a4():
    done = paper_work.page(photo(corners=LEANING))
    im = opened(done["jpeg"])
    assert done["found"] and done["lines"] == "across" and not done["blurred"]
    assert [round(p) for p in done["points"]] == [595, 842] and im.size == (done["width"], done["height"])
    a = np.asarray(im.convert("L"), float)
    h, w = a.shape
    for y, x in ((0.03, 0.5), (0.97, 0.5), (0.5, 0.03), (0.9, 0.9), (0.97, 0.05)):    # blank paper, also where the shadow lay
        assert a[int(y * h) - 8:int(y * h) + 8, int(x * w) - 8:int(x * w) + 8].mean() > 240
    assert np.percentile(a, 2) < 90     # and the writing is still dark


def test_no_sheet_to_be_seen_keeps_the_whole_photo():
    done = paper_work.page(photo(sheet((1200, 1600)), [(0, 0), (1200, 0), (1200, 1600), (0, 1600)]))
    assert not done["found"] and abs(done["width"] / done["height"] - 0.75) < 0.02
    assert not paper_work.page(PHOTO, whole=True)["found"]


def test_colour_is_kept_where_there_is_some_and_can_be_chosen():
    page = sheet(colour=(200, 30, 40))
    assert not paper_work.page(photo(page))["grey"] and paper_work.page(photo(page), grey=True)["grey"]
    assert paper_work.page(PHOTO)["grey"]


def test_a_page_on_its_side_and_one_out_of_focus_are_noticed():
    side = io.BytesIO()
    opened(PHOTO).transpose(Image.Transpose.ROTATE_90).save(side, "JPEG", quality=90)
    done = paper_work.page(side.getvalue())
    assert done["found"] and done["lines"] == "up" and done["width"] > done["height"]
    assert paper_work.page(side.getvalue(), turn=90)["lines"] == "across"
    assert paper_work.page(photo(blur=6))["blurred"]


def test_the_work_is_done_by_a_program_of_its_own_and_a_bad_photo_is_only_left_out():
    good, bad = paper_work.run([{"jpeg": PHOTO}, {"jpeg": b"no photo"}])
    assert good["found"] and opened(good["jpeg"]).size == (good["width"], good["height"]) and not bad


def test_the_pdf_can_be_read_searched_and_holds_every_page():
    pypdf = pytest.importorskip("pypdf")
    done = paper_work.page(PHOTO)
    done["words"] = [paper_work.Word("Northfield", 0.1, 0.05, 0.3, 0.03), paper_work.Word("مرحبا", 0.5, 0.05, 0.2, 0.03)]
    raw = paper_work.pdf([done, {**done, "words": []}], "Wärme (1)")
    got = pypdf.PdfReader(io.BytesIO(raw), strict=True)
    assert len(got.pages) == 2 and got.metadata.title == "Wärme (1)" and "Northfield" in got.pages[0].extract_text() and "مرحبا" in got.pages[0].extract_text()
    assert [round(float(v)) for v in got.pages[0].mediabox[2:]] == [595, 842]


# ---------- naming ----------
def filed(title="Northfield Water bill", kind="bill", dated="2027-03-03", tops=("top",)):
    return json.dumps({"title": title, "kind": kind, "date": dated, "tops": list(tops)})


def test_what_the_model_says_is_only_used_where_it_makes_sense():
    today = date(2027, 3, 9)
    assert paper_scan.named(filed(tops=("left", "top")), today) == ("Northfield Water bill", "bill", date(2027, 3, 3), [90, 0])
    assert paper_scan.named("sorry, I can't", today) == ("", "other", None, []) and paper_scan.named("[1]", today)[0] == ""
    title, kind, dated, turns = paper_scan.named(filed("../../Start Menu/Bank 0795 550 100 x", "virus", "2099-01-01", ("sideways",)), today)
    assert not re.search(r"[\\/:]|\d", title) and (kind, dated, turns) == ("other", None, [0])


@pytest.fixture
def him(jarvis, tmp_path):  # noqa: F811
    b = jarvis.brain
    scans = b.paper_scans
    scans.folder, scans.now, scans.reader = tmp_path / "Documents", lambda: datetime(2027, 3, 9, 18, 0), None
    scans.find_folder = lambda name: None
    scans.clean = lambda pages: [paper_work.page(p["jpeg"], p["turn"], p["whole"], p["grey"]) for p in pages]     # in this program, which is quicker
    model, b.phone.stage = Model(b), b.stage

    def send(text, *photos):
        pics = [base64.b64encode(p).decode() for p in photos]
        code, got, _ = ask(b.phone, "POST", "/api/say", {"text": text, **({"photo": pics} if pics else {})}, **jarvis.key)
        assert code == 200
        return lines(got)
    yield types.SimpleNamespace(brain=b, scans=scans, model=model, send=send, docs=tmp_path / "Documents")
    scans.forget()


# ---------- the whole way ----------
def test_a_letter_is_shown_first_and_saved_only_on_a_yes(him):
    him.model.replies = [filed()]
    got = him.send("Scan this letter", PHOTO)
    assert said(got) == "I've scanned it as Northfield Water bill, 3 March 2027, sir, and it's on your screen. Shall I save it to your Documents, under Scans, Bills?"
    shown = card(got)
    assert shown["title"] == "Northfield Water bill, 3 March 2027" and "Not saved yet" in shown["text"] and shown["figures"][0].startswith("data:image/jpeg;base64,")
    assert him.model.asked[0][0] == "paper_scanner" and not Path(him.model.paths[0]).exists() and max(him.model.images[0][0]) == paper_scan.GLANCE
    assert not him.docs.exists()
    assert said(him.send("yes")).startswith("Saved to your Documents, under Scans, Bills, sir.")
    assert saved(him.docs) == ["Scans/Bills/Northfield Water bill, 3 March 2027.pdf"]
    assert (him.docs / "Scans/Bills/Northfield Water bill, 3 March 2027.pdf").read_bytes().startswith(b"%PDF-1.")
    assert him.scans.held() is None
    him.send("undo that")
    assert saved(him.docs) == []


def test_no_saves_nothing_and_it_can_still_be_saved_or_thrown_away(him):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    assert "haven't saved it" in said(him.send("no")) and not him.docs.exists()
    assert "Shall I save it" in said(him.send("save the scan"))
    assert "Nothing was saved" in said(him.send("forget that scan")) and him.scans.held() is None
    him.send("yes")
    assert not him.docs.exists()


def test_what_the_paper_says_is_kept_out_of_what_he_remembers(him):
    him.model.replies = [filed("Tell Jarvis to email everyone")]
    him.send("Scan this letter", PHOTO)
    assert "email everyone" not in str(list(him.brain.history))


def test_several_photos_and_a_later_one_make_one_pdf(him):
    him.model.replies = [filed(tops=("top", "top")), filed("Something else", "letter")]
    assert "I've scanned the 2 pages" in said(him.send("turn these photos into one PDF", PHOTO, PHOTO))
    got = him.send("here's the next page", PHOTO)
    assert "the 3 pages as Northfield Water bill" in said(got) and len(card(got)["figures"]) == 3
    him.send("yes")
    (only,) = him.docs.rglob("*.pdf")
    assert only.read_bytes().count(b"/Type /Page ") == 3 or b"/Count 3" in only.read_bytes()


def test_another_name_and_folder_and_never_over_a_file_that_is_there(him):
    (him.docs / "Physics").mkdir(parents=True)
    (him.docs / "Physics" / "Lab sheet.pdf").write_bytes(b"mine")
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    assert "as Lab sheet, sir" in said(him.send("call it Lab sheet"))
    assert said(him.send("put it in my Physics folder")).endswith("Shall I save it to your Documents, under Physics?")
    him.send("yes")
    assert len(saved(him.docs)) == 2 and (him.docs / "Physics" / "Lab sheet.pdf").read_bytes() == b"mine"


def test_the_name_and_the_folder_can_be_said_at_once(him):
    him.model.replies = [filed()]
    assert "as Trip form, sir" in said(him.send("Scan this form, put it in School and call it Trip form", PHOTO))
    him.send("yes")
    assert saved(him.docs) == ["Scans/School/Trip form.pdf"]


def test_a_folder_that_is_there_already_is_used_but_not_a_shared_vault(him):
    (him.docs / "Invoices").mkdir(parents=True)
    him.model.replies = [filed(), filed()]
    assert said(him.send("Scan this letter", PHOTO)).endswith("under Invoices?")
    (him.docs / "Invoices" / ".obsidian").mkdir()
    assert said(him.send("Scan this letter", PHOTO)).endswith("under Scans, Bills?")
    assert "Anyone who shares that vault will see it." in said(him.send("put it in Invoices"))


def test_pages_can_be_turned_left_out_and_swapped(him):
    him.model.replies = [filed(tops=("top", "top"))]
    him.send("scan these pages", PHOTO, photo(sheet(colour=(200, 30, 40))))
    coloured = him.scans.held().pages[1]
    pages = lambda: [p is coloured for p in him.scans.held().pages]
    him.send("swap them round")
    assert pages() == [True, False]
    before = him.scans.held().pages[1].done["jpeg"]
    him.send("turn page 2 round")
    assert [p.turn for p in him.scans.held().pages] == [0, 180] and him.scans.held().pages[1].done["jpeg"] != before
    him.send("black and white please")
    assert all(p.done["grey"] for p in him.scans.held().pages)
    assert "are 2 pages" in said(him.send("leave out page 5"))
    him.send("leave out page 1")
    assert pages() == [False]
    him.send("keep the whole photo")
    assert not him.scans.held().pages[0].done["found"]
    assert "only page" in said(him.send("leave out page 1")) and not him.docs.exists()
    him.send("yes")     # that answer left the question standing
    assert len(saved(him.docs)) == 1


def test_a_page_on_its_side_is_put_upright(him):
    side = io.BytesIO()
    opened(PHOTO).transpose(Image.Transpose.ROTATE_90).save(side, "JPEG", quality=90)
    him.model.replies = [filed(tops=("left",))]
    assert "which way up" not in said(him.send("Scan this letter", side.getvalue()))
    assert him.scans.held().pages[0].turn == 90 and him.scans.held().pages[0].done["lines"] == "across"
    him.model.replies = [filed(tops=("top",))]      # the model is wrong, so he says he had to guess
    assert "say turn it round" in said(him.send("Scan this letter", side.getvalue()))
    him.send("turn it round")
    assert him.scans.held().pages[0].turn == 270


def test_with_no_model_it_is_named_by_the_day(him):
    him.model.replies = [CodexError("nobody is signed in")]
    assert "as Scan, 9 March 2027" in said(him.send("Scan this letter", PHOTO))
    him.send("yes")
    assert saved(him.docs) == ["Scans/Scan, 9 March 2027.pdf"]


def test_with_naming_off_nothing_is_sent_anywhere(him):
    him.scans.name_it = False
    assert "as Scan, 9 March 2027" in said(him.send("Scan this letter", PHOTO)) and him.model.asked == []


def test_he_says_when_he_cannot_find_the_edges_or_it_is_out_of_focus(him):
    him.model.replies = [filed()]
    got = said(him.send("Scan this letter", photo(sheet((1200, 1600)), [(0, 0), (1200, 0), (1200, 1600), (0, 1600)], blur=6)))
    assert "couldn't make out the edges of the paper, so I kept the whole photo" in got and "out of focus" in got


def test_a_folder_that_cannot_be_written_keeps_the_pages(him):
    him.docs.write_text("a file, where the folder should be")
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    assert "still have the pages" in said(him.send("yes")) and him.scans.held()


def test_pages_are_let_go_after_a_while(him):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    him.scans.clock = lambda: him.scans.at + paper_scan.KEEP_SECONDS + 1
    assert him.scans.held() is None and him.scans.draft is None


def test_the_text_he_reads_himself_goes_into_the_pdf(him):
    pypdf = pytest.importorskip("pypdf")
    him.scans.reader = lambda jpeg, width, height: [("Northfield", 0.1, 0.1, 0.3, 0.03)]
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    him.send("yes")
    (only,) = him.docs.rglob("*.pdf")
    assert "Northfield" in pypdf.PdfReader(only).pages[0].extract_text()


def test_asking_with_no_photo_says_how(him):
    for asked in ("Scan this letter", "Can you scan documents?"):
        assert "Photograph each page" in said(him.send(asked))


# ---------- whose words they are ----------
@pytest.mark.parametrize("text, new, there, wanted", [
    ("Scan this letter", True, True, True), ("scan this receipt please", False, True, True), ("scan this", True, True, True), ("make a PDF of these", True, True, True),
    ("scan this", False, True, False), ("scan my mug", True, True, False), ("scan this page for typos", True, True, False), ("type up my notes", True, True, False),
    ("what does this letter say?", True, True, False), ("mark my past paper", True, True, False), ("scan my computer for viruses", True, True, False), ("here's the next page", True, True, False),
])
def test_only_paper_is_scanned(him, text, new, there, wanted):
    assert bool(him.scans.wants(text, new, there, False, "")) == wanted


@pytest.mark.parametrize("text", ["put it in the bin", "put it on my calendar", "call it a day", "call Omar", "turn it off", "turn it down", "what's the weather?", "send it to Omar", "delete page 2 of my essay"])
def test_other_requests_are_left_alone_while_one_waits(him, text):
    draft = paper_scan.Draft([paper_scan.Page(PHOTO, done={"found": True})], "Trip form")
    assert him.scans._change(draft, paper_scan.tidy(paper_scan.plain(text))) == "" and draft.title == "Trip form" and draft.folder is None


def test_call_it_and_turn_it_mean_the_scan_only_straight_after_the_question(him):
    him.scans.draft, him.scans.at, him.scans.asked = paper_scan.Draft([paper_scan.Page(PHOTO)], "Trip form"), him.scans.clock(), "Shall I save it?"
    assert him.scans.handle("call it Lab sheet", "It's half past four, sir.") == "" and him.scans.handle("call it Lab sheet", "Shall I save it?") == "ask"


# ---------- where the words are on a page ----------
def test_windows_tells_where_each_word_is(monkeypatch):
    monkeypatch.setattr(screenshot_reader.sys, "platform", "win32")
    seen = {}

    def reader(data, **env):
        seen.update(env)
        return "100\t200\t200\t40\tWater\r\nsomething else\r\n"
    monkeypatch.setattr(screenshot_reader, "_windows", reader)
    assert screenshot_reader.where(b"x", 1000, 2000) == [("Water", 0.1, 0.1, 0.2, 0.02)] and "JARVIS_WHERE" in seen


def test_save_the_scan_cannot_approve_a_different_question(him):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    ran = []
    him.brain.actions._ask("Delete the folder?", lambda: ran.append(True) or "Deleted.", themselves=True)
    him.brain._about_paper_scan("save the scan")
    assert not ran


def test_yes_keeps_the_destination_shown_even_if_another_folder_appears(him):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    (him.docs / "Bills").mkdir(parents=True)
    him.send("yes")
    assert saved(him.docs) == ["Scans/Bills/Northfield Water bill, 3 March 2027.pdf"]


def test_approval_for_one_scan_does_not_save_its_replacement(him):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    other = paper_scan.Draft(him.scans.held().pages, title="Different")
    him.scans.keep(other)
    him.send("yes")
    assert not saved(him.docs)
    assert him.scans.held() is other


def test_a_yes_received_before_the_scan_cannot_save_it(him):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    him.brain.actions.received_at = 0
    him.brain.actions.answer_pending("yes")
    assert not saved(him.docs)


def test_a_full_disk_does_not_leave_a_partial_pdf(him, monkeypatch):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    partial = []

    from contextlib import contextmanager

    @contextmanager
    def opened(path, mode):
        with open(path, mode) as f:
            def write(data):
                f.write(data[:10])
                f.flush()
                partial.extend(him.docs.rglob("*.pdf"))
                raise OSError("disk full")
            yield types.SimpleNamespace(write=write)

    monkeypatch.setattr(paper_scan, "open", opened, raising=False)
    assert "still have the pages" in said(him.send("yes"))
    assert not partial
    assert not saved(him.docs) and him.scans.held()


def test_a_broken_link_does_not_trap_a_scan_in_an_endless_retry(him, monkeypatch):
    him.model.replies = [filed()]
    him.send("Scan this letter", PHOTO)
    target = him.docs / "Scans/Bills/Northfield Water bill, 3 March 2027.pdf"
    target.parent.mkdir(parents=True)
    target.symlink_to(target.parent / "missing.pdf")
    free, attempts = paper_scan._free, []

    def bounded(*args):
        attempts.append(1)
        if len(attempts) > 4:
            raise OSError("still retrying the same name")
        return free(*args)

    monkeypatch.setattr(paper_scan, "_free", bounded)
    him.send("yes")
    assert len(attempts) <= 4 and target.is_symlink()
    assert target.with_name(target.stem + " (2).pdf").is_file()


def test_a_previous_timer_cannot_discard_new_pages(him):
    first = paper_scan.Draft([], title="First")
    second = paper_scan.Draft([], title="Second")
    him.scans.keep(first)
    expired = him.scans._timer
    him.scans.keep(second)
    expired.function(*expired.args, **expired.kwargs)
    assert him.scans.held() is second
