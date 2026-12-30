"""Finding and opening files by voice (jarvis/files.py), on a folder of made-up files."""
import os
import unicodedata
from datetime import datetime, timedelta

import pytest

from jarvis.actions import Action, ActionRunner, Plan, planner_prompt
from jarvis.actions.apps import find_app
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.files import Files, Index, make_files, parse

from test_actions import START_APPS, FakeOutlook, FakePC

CFG = load_config()
NOW = datetime(2026, 12, 22, 14, 20)  # a Tuesday
DAY = timedelta(days=1)

TREE = {  # path: how long ago it was last changed
    "Downloads/Chemistry Past Paper 2023.pdf": DAY,
    "Downloads/chem_unit4_notes.pdf": 9 * DAY,
    "Downloads/Physics_Data_Booklet.pdf": DAY,
    "Downloads/holiday.zip": timedelta(hours=2),
    "Downloads/DiscordSetup.exe": timedelta(hours=1),
    "Documents/English/English essay draft 1.docx": 20 * DAY,
    "Documents/English/English essay final.docx": 3 * DAY,
    "Documents/English/Macbeth.docx": 2 * DAY,
    "Documents/Economics/Supply and demand.pptx": 5 * DAY,
    "Documents/Budget 2026.xlsx": 6 * DAY,
    "Documents/~$Budget 2026.xlsx": timedelta(minutes=5),
    "Documents/shopapp/package.json": DAY,
    "Documents/shopapp/build/English essay copy.docx": timedelta(hours=1),
    "Documents/shopapp/node_modules/x/chemistry.pdf": timedelta(hours=1),
    "Pictures/Screenshots/Screenshot 2026-12-22.png": timedelta(hours=3),
}


@pytest.fixture(autouse=True)
def created_when_changed(monkeypatch):
    """Windows says when a file was made, which for these is just now."""
    monkeypatch.setattr("jarvis.files._created", lambda st: st.st_mtime)


@pytest.fixture
def home(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("u")  # the test's own name would count as a folder's
    for name, ago in TREE.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(name.encode())
        t = (NOW - ago).timestamp()
        os.utime(p, (t, t))
    return tmp_path


class Files_(Files):
    """Files with the opening written down instead of done."""

    def __init__(self, home, **kw):
        self.opened, self.shown = [], []
        super().__init__(Index([home / "Downloads", home / "Documents", home / "Pictures"]), now=lambda: NOW,
                         opener=lambda p: self.opened.append(os.path.basename(p)),
                         reveal=lambda p: self.shown.append(os.path.basename(p)), **kw)


@pytest.fixture
def files(home):
    return Files_(home)


# ---------- the clear match ----------
@pytest.mark.parametrize("said,opened", [
    ("Find the chemistry PDF I downloaded yesterday.", "Chemistry Past Paper 2023.pdf"),
    ("Open my latest English essay", "English essay final.docx"),
    ("Hey Jarvis, can you pull up the supply and demand slides please?", "Supply and demand.pptx"),
    ("open the budget spreadsheet", "Budget 2026.xlsx"),
    ("open budget 2026", "Budget 2026.xlsx"),
    ("open the physics data booklet", "Physics_Data_Booklet.pdf"),
    ("find my chemistry unit four notes", "chem_unit4_notes.pdf"),
    ("open the last screenshot", "Screenshot 2026-12-22.png"),
    ("open the document I was working on", "Macbeth.docx"),
    ("open the Mcbeth essay", "Macbeth.docx"),  # as it might be misheard, and "essay" isn't in its name
    ("get me the PDF about physics from my downloads folder", "Physics_Data_Booklet.pdf"),
    ("open budget 2026.xlsx", "Budget 2026.xlsx"),
])
def test_opens_the_clear_match(files, said, opened):
    assert "Opening" in files.handle(said)
    assert files.opened == [opened]


def test_opens_a_folder(files):
    assert "Economics" in files.handle("open my economics folder")
    assert files.opened == ["Economics"]


# ---------- several fit ----------
def test_asks_which_and_opens_the_one_named(files):
    said = files.handle("open the chemistry PDF")
    assert said.endswith("Which one?") and "past paper 2023" in said.lower() and "yesterday" in said
    assert files.opened == []
    assert "Opening" in files.handle("the second one")
    assert files.opened == ["chem_unit4_notes.pdf"]


@pytest.mark.parametrize("answer,opened", [
    ("the past paper", "Chemistry Past Paper 2023.pdf"), ("The first one, please.", "Chemistry Past Paper 2023.pdf"),
    ("number two", "chem_unit4_notes.pdf"), ("the newest", "Chemistry Past Paper 2023.pdf"),
    ("the one from yesterday", "Chemistry Past Paper 2023.pdf"), ("open the unit 4 one", "chem_unit4_notes.pdf"),
    ("the older one", "chem_unit4_notes.pdf"),
])
def test_answers(files, answer, opened):
    files.handle("open the chemistry PDF")
    files.handle(answer)
    assert files.opened == [opened]


@pytest.mark.parametrize("said", ["neither", "none of them", "no", "never mind"])
def test_can_be_declined(files, said):
    files.handle("open the chemistry PDF")
    assert files.handle(said) and not files.opened
    assert files.handle("the second one") is None


@pytest.mark.parametrize("said", ["what time is it", "open spotify", "what chemistry homework is due", "email Omar the notes"])
def test_other_requests_are_not_answers(files, said):
    files.handle("open the chemistry PDF")
    assert files.handle(said) is None and not files.opened


def test_an_answer_long_after_is_not_one(home):
    now = [NOW]
    files = Files_(home)
    files.now = lambda: now[0]
    files.handle("open the chemistry PDF")
    now[0] += timedelta(minutes=5)
    assert files.handle("the second one") is None


def test_copies_of_one_download_count_once(home):
    for name in ("Downloads/Biology syllabus.pdf", "Downloads/Biology syllabus (1).pdf"):
        (home / name).write_bytes(b"same")
    files = Files_(home)
    files.handle("open the biology syllabus PDF")
    assert len(files.opened) == 1


def test_wrong_one_offers_the_others(files):
    files.handle("open my latest English essay")
    said = files.handle("no, not that one")
    assert "draft 1" in said.lower()
    files.handle("yes")
    assert files.opened == ["English essay final.docx", "English essay draft 1.docx"]


# ---------- where, and what ----------
def test_says_where_it_is_then_opens_it(files):
    said = files.handle("where did I save the budget spreadsheet?")
    assert "Documents" in said and files.opened == []
    files.handle("open it")
    assert files.opened == ["Budget 2026.xlsx"]


def test_shows_it_in_its_folder(files):
    files.handle("open the budget spreadsheet")
    assert files.handle("show me where it is")
    assert files.shown == ["Budget 2026.xlsx"]


def test_what_did_i_download(files):
    said = files.handle("what did I download yesterday?").lower()
    assert "chemistry past paper" in said and "physics data booklet" in said and "holiday" not in said
    assert files.opened == []


def test_nothing_from_that_day_offers_what_there_is(files):
    said = files.handle("open the budget spreadsheet I made yesterday")
    assert "yesterday" in said and "Budget 2026" in said and files.opened == []
    files.handle("yes please")
    assert files.opened == ["Budget 2026.xlsx"]


def test_a_program_is_shown_never_run(files):
    said = files.handle("open my latest download")
    assert files.opened == [] and files.shown == ["DiscordSetup.exe"] and "folder" in said


def test_says_so_when_there_is_none(files):
    assert "couldn't find" in files.handle("find the geography PDF I downloaded yesterday")


def test_finds_a_file_that_has_just_arrived(home):
    files = Files_(home)
    files.handle("open the budget spreadsheet")
    (home / "Downloads" / "Geography fieldwork.pdf").write_bytes(b"x")
    files.index.fresh_seconds = 0
    files.handle("open the geography PDF")
    assert files.opened[-1] == "Geography fieldwork.pdf"


def test_a_deleted_file_is_not_offered(home):
    files = Files_(home)
    files.handle("where is the budget spreadsheet")
    (home / "Documents/Budget 2026.xlsx").unlink()
    assert "couldn't find" in files.handle("open the budget spreadsheet")


def test_the_choices_go_on_the_display(files):
    cards = []
    files.stage = type("Stage", (), {"put_up": lambda self, title, text, **kw: cards.append(text)})()
    files.handle("open the chemistry PDF")
    assert "Chemistry Past Paper 2023.pdf" in cards[0] and "chem_unit4_notes.pdf" in cards[0]


# ---------- not about files ----------
@pytest.mark.parametrize("said", [
    "open spotify", "open the calculator", "open chemistry", "find a PDF about the Cold War", "find me a video about cells",
    "find a good restaurant in Amman", "find my phone", "find the area of a circle", "where is Petra",
    "show me the latest news", "show me pictures of cats", "search for flights to London", "open my email",
    "find the email from Sara about the PDF", "open the latest essay on Toddle", "open the thing I was working on",
    "find the chemistry PDF and email it to Omar", "delete the chemistry PDF", "move the chemistry PDF to my desktop",
    "rename the budget spreadsheet", "what is a PDF", "write an English essay", "the second one", "yes", "open the file",
    "make a spreadsheet", "where did I go wrong", "open a new document", "open a Word document", "open a spreadsheet",
])
def test_left_alone(files, said):
    assert files.handle(said) is None
    assert files.opened == [] and files.shown == []


@pytest.mark.parametrize("said,start,end", [
    ("yesterday", "12-21 00", "12-22 00"), ("this morning", "12-22 00", "12-22 12"), ("on Friday", "12-18 00", "12-19 00"),
    ("last week", "12-13 00", "12-20 00"), ("three days ago", "12-19 00", "12-20 00"), ("last month", "11-01 00", "12-01 00"),
    ("in November", "11-01 00", "12-01 00"), ("today", "12-22 00", "12-23 00"),
])
def test_dates(said, start, end):
    want = parse(f"open the PDF I downloaded {said}", NOW)
    assert (want.since.strftime("%m-%d %H"), want.until.strftime("%m-%d %H")) == (start, end)


# ---------- in Jarvis ----------
class PC(FakePC):
    def __init__(self, **apps):
        super().__init__()
        self.extra = [{"Name": n, "AppID": n} for n in apps.get("apps", ())]

    def resolve(self, what):
        a = find_app(what, self.extra)
        return ("app", a["Name"], a["AppID"]) if a else super().resolve(what)


def brain(home, apps=(), ask=None):
    def no_model(prompt, model, effort, **kw):
        raise AssertionError("no model call expected")
    b = Brain(CFG, ask=ask or no_model, actions=ActionRunner(PC(apps=apps), FakeOutlook(), user="sir", settle_seconds=0),
              files=Files_(home))
    return b


def test_answered_with_no_model_call(home):
    b = brain(home)
    r = b.instant("Find the chemistry PDF I downloaded yesterday.")
    assert b.files.opened == ["Chemistry Past Paper 2023.pdf"] and r.details["steps"]
    assert b.history[-1][1] == r.text


@pytest.mark.parametrize("said,app", [
    ("open budget 2026", "Budget 2026"), ("open Word", "Microsoft.Office.WINWORD.EXE.15"),
    ("open my downloads", "x"), ("open Spotify", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
])
def test_apps_and_folders_still_win(home, said, app):
    b = brain(home, apps=("Budget 2026",))
    b.instant(said)
    assert ("open", app) in b.actions.pc.calls and b.files.opened == []


def test_a_question_about_files_does_not_answer_the_email(home):
    b = brain(home)
    b.actions.run(Plan(actions=[Action("email_draft", to="Omar", subject="Hi", text="Hello")]))
    b.instant("open the chemistry PDF")
    b.instant("the first one")
    assert b.files.opened == ["Chemistry Past Paper 2023.pdf"]
    assert ("send",) not in b.actions.outlook.calls and b.actions.outlook.has_draft


def test_cancel_drops_the_question(home):
    b = brain(home)
    b.instant("open the chemistry PDF")
    assert b.cancel_pending()
    assert b.instant("the second one") is None


def test_the_planner_can_open_files_too(home):
    b = brain(home)
    b.actions.files = b.files
    said = b.actions.run(Plan(say="Opening it.", actions=[Action("open_file", "latest English essay"), Action("volume", "mute")]))
    assert b.files.opened == ["English essay final.docx"] and "English essay final" in said
    assert "Which one?" in b.actions.run(Plan(actions=[Action("open_file", "chemistry PDF")]))
    b.instant("the second one")
    assert b.files.opened[-1] == "chem_unit4_notes.pdf"
    assert "open_file" in planner_prompt("x", user="sir", name="Jarvis")
    assert "open_file" not in planner_prompt("x", user="sir", name="Jarvis", files=False)


def test_on_when_the_config_has_no_section(home, monkeypatch):
    monkeypatch.setattr("jarvis.files.usual_folders", lambda: [home / "Downloads"])
    cfg = load_config()
    cfg.raw.pop("files", None)
    assert make_files(cfg, FakePC()) is not None
    cfg.raw["files"] = {"enabled": False}
    assert make_files(cfg, FakePC()) is None


# ---------- found by trying it on a real, full PC ----------
def put(home, name, ago=DAY):
    p = home / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(name.encode())
    os.utime(p, ((NOW - ago).timestamp(),) * 2)


def test_knows_what_school_work_is_called(home):
    put(home, "Documents/Economics/IA econ portfolio.docx")
    put(home, "Documents/TOK exhibition v3.docx")
    files = Files_(home)
    files.handle("open my economics IA")
    files.handle("find my TOK exhibition")
    assert files.opened == ["IA econ portfolio.docx", "TOK exhibition v3.docx"]


def test_a_friends_work_is_not_mine(home):
    put(home, "Documents/English/Friends Work/Julie English essay.docx", timedelta(hours=1))
    files = Files_(home)
    files.handle("open my latest English essay")
    files.handle("open Julie's English essay")
    assert files.opened == ["English essay final.docx", "Julie English essay.docx"]


def test_a_note_about_essays_does_not_beat_the_essay(home):
    put(home, "Documents/English/Sample English essay - files.md", timedelta(hours=1))
    files = Files_(home)
    files.handle("open my latest English essay")
    assert files.opened == ["English essay final.docx"]


def test_pictures_deep_in_code_are_not_my_screenshots(home):
    put(home, "Documents/shopapp/docs/test/screenshots/screenshot login.png", timedelta(hours=1))
    files = Files_(home)
    files.handle("open the last screenshot")
    assert files.opened == ["Screenshot 2026-12-22.png"]


def test_a_stray_package_json_in_downloads_hides_nothing(home):
    put(home, "Downloads/package.json")
    put(home, "Downloads/a/b/c/Geography fieldwork.pdf")
    files = Files_(home)
    files.handle("open the geography PDF")
    assert files.opened == ["Geography fieldwork.pdf"]


def test_the_folder_with_just_that_name(home):
    put(home, "Documents/Economics/shared economics/x.txt")
    put(home, "Documents/Archive/Economics/x.txt")
    files = Files_(home)
    files.handle("open the economics folder")
    assert files.opened == ["Economics"] and files._last.path == str(home / "Documents" / "Economics")


def test_unpacked_files_are_not_downloads(home):
    put(home, "Downloads/game/readme.txt", timedelta(minutes=1))
    said = Files_(home).handle("what did I download today?")
    assert "readme" not in said and "2 files" in said and "holiday" in said


def test_says_pdf_properly(files):
    assert "the PDF about padel" in files.handle("find the PDF about padel")


def test_code_projects_come_last(home):
    put(home, "Documents/shopapp/screenshots/login screenshot.png", timedelta(hours=1))
    put(home, "Documents/shopapp/Release plan.docx")
    files = Files_(home)
    files.handle("open the last screenshot")
    files.handle("open the release plan document")
    assert files.opened == ["Screenshot 2026-12-22.png", "Release plan.docx"]


def test_where_did_i_save_is_always_a_file(home):
    put(home, "Documents/Chemistry lab log.docx")
    assert "Chemistry lab log" in Files_(home).handle("where did I save the chemistry lab log")


def test_past_papers(home):
    put(home, "Downloads/Economics paper 1 HL markscheme.pdf")
    files = Files_(home)
    files.handle("find the economics paper one mark scheme")
    assert files.opened == ["Economics paper 1 HL markscheme.pdf"]


def test_a_misheard_app_is_not_a_file_that_sounds_like_it(home):
    put(home, "Documents/Toddle.docx")
    files = Files_(home)
    assert files.handle("open Toddel") is None and not files.opened


def test_my_browser_profile_is_not_a_file(home):
    from jarvis.actions.profiles import Profiles

    put(home, "Documents/School profile.pdf")
    b = brain(home)
    b.actions.profiles = Profiles.from_config({"school": {"account": "me@school.edu"}})
    assert b._file("open my school profile") is None and b.files.opened == []


def test_paper_one_is_not_paper_two(home):
    put(home, "Downloads/Economics paper 2 TZ1 HL markscheme.pdf", timedelta(hours=1))
    put(home, "Downloads/Economics paper 1 TZ3 HL markscheme.pdf")
    files = Files_(home)
    files.handle("find the economics paper one mark scheme")
    assert files.opened == ["Economics paper 1 TZ3 HL markscheme.pdf"]


def test_a_picture_called_screen_is_not_a_screenshot(home):
    put(home, "Pictures/screen.png", timedelta(minutes=1))
    files = Files_(home)
    files.handle("open the last screenshot")
    assert files.opened == ["Screenshot 2026-12-22.png"]


def test_names_kinds_properly(files):
    assert "a program from today" in files.handle("what did I download today?")


def test_a_folder_of_app_pictures_is_not_my_screenshots(home):
    put(home, "Documents/Work/screenshots/5_quiz.png", timedelta(minutes=1))
    files = Files_(home)
    files.handle("open the last screenshot")
    assert files.opened == ["Screenshot 2026-12-22.png"]


@pytest.mark.parametrize("said", ["look through my stuff for my physics IA", "search through my files for my physics IA", "go through my computer and find my physics IA"])
def test_looking_through_his_things(said):
    assert parse(said, datetime.now()).asked == "physics ia"


@pytest.mark.parametrize("said", ["open the latest chemistry PDF and print it", "open my latest English essay and save it as a PDF", "find the chemistry PDF and delete it"])
def test_what_is_to_be_done_with_the_file_next_isnt_part_of_its_name(files, said):
    assert files.handle(said) is None and not files.opened


def test_a_name_with_a_small_digit_in_it(tmp_path):
    for name in ("CO₂ lab.docx", "Room 12 m².txt", "Macbeth.docx"):
        (tmp_path / name).write_text("x")
    opened = []
    files = Files(Index([tmp_path]), opened.append, None)
    assert [f.name for f in files.index.files() if "lab" in f.words] == ["CO₂ lab.docx"]
    files.handle("open my macbeth document")
    assert [os.path.basename(p) for p in opened] == ["Macbeth.docx"]


def test_a_name_with_its_accents_written_apart(tmp_path):
    for name in ("Müller essay.docx", "Café menu.pdf"):
        (tmp_path / unicodedata.normalize("NFD", name)).write_text("x")
    opened = []
    files = Files(Index([tmp_path]), opened.append, None)
    for said in ("open my Müller essay", "open the café menu"):
        files.handle(said)
    assert [unicodedata.normalize("NFC", os.path.basename(p)) for p in opened] == ["Müller essay.docx", "Café menu.pdf"]


def test_what_a_job_made_is_found_but_not_its_copy_of_what_is_already_there(tmp_path):
    made, home = tmp_path / "errands", tmp_path / "Downloads"
    (made / "2026-12-29 0058 Citations" / "original").mkdir(parents=True)
    home.mkdir()
    for f in (home / "Lab report (5).docx", made / "2026-12-29 0058 Citations" / "original" / "Lab report (5).docx", made / "2026-12-29 0058 Citations" / "Lab report (6).docx"):
        f.write_text("x")
    listed = [type(home)(f.path) for f in Index([home], made=made).files(fresh=True) if not f.folder]
    assert sorted(f.name for f in listed) == ["Lab report (5).docx", "Lab report (6).docx"] and home / "Lab report (5).docx" in listed


def test_empty_or_huge_file_choice_does_not_open_a_match(files):
    assert files.handle("Open the chemistry PDF")
    for words in ("", "٩" * 5000):
        files.handle(words)
        assert not files.opened
