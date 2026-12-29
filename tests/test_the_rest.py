"""Made-up lists. Score the resulting list, exceptions and number of yeses, as in live_screen_jobs.
    python -m pytest -q tests/test_the_rest.py -k score
No sign-in or native input. Excel below stands in at the COM session boundary.
"""
import json
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as Obj

import pytest

import test_new_pc
import test_screen
from test_shown import brain, say

from jarvis import file_moves, the_rest, the_rest_files
from jarvis.actions.pc import ActionError
from jarvis.conversation import hidden
from jarvis.shown_watch import Recorder, Spot
from jarvis.the_rest_excel import Excel
from jarvis.the_rest_files import folder
from jarvis.the_rest_screen import window


class Display:
    def __init__(self):
        self.cards = []

    def put_up(self, title, text, **kw):
        self.cards.append((title, text, kw))


class Cell:
    HasFormula = False
    NumberFormat = "General"

    def __init__(self, row, col, values):
        self.row, self.col, self.values = row, col, values

    @property
    def Value2(self):
        return self.values[self.row - 1][self.col - 1]

    @Value2.setter
    def Value2(self, value):
        self.values[self.row - 1][self.col - 1] = value.removeprefix("'") if isinstance(value, str) else value

    def ClearContents(self):
        self.Value2 = None


class Sheet(Excel):
    ProtectContents = ProtectDrawingObjects = ProtectScenarios = False
    Visible, Name = -1, "List"
    ListObjects = Obj(Count=0)

    def __init__(self, rows):
        super().__init__(None)
        self.values = [list(row) for row in rows]
        self.path = "Numbers.xlsx"
        self.cells = {}

    def PivotTables(self):
        return self.ListObjects

    def Cells(self, r, c):
        return self.cells.setdefault((r, c), Cell(r, c, self.values))

    def Range(self, a, b):
        rows = tuple(tuple(r[a.col - 1:b.col]) for r in self.values[a.row - 1:b.row])
        return Obj(Value2=rows if (a.row, a.col) != (b.row, b.col) else rows[0][0],
                   Row=a.row, Column=a.col, Rows=Obj(Count=len(rows)), Columns=Obj(Count=len(rows[0])),
                   MergeCells=False, HasFormula=False, Hyperlinks=Obj(Count=0),
                   EntireRow=Obj(Hidden=False), EntireColumn=Obj(Hidden=False))

    @contextmanager
    def session(self, editing=False):
        region = self.Range(self.Cells(1, 1), self.Cells(len(self.values), len(self.values[0])))
        yield Obj(Hwnd=123, ActiveCell=Obj(CurrentRegion=region)), Obj(FullName=self.path, ActiveSheet=self)


def model(op, template, change="keep", a="", b="", *, col=0, examples=(1, 2), items=None):
    def ask(prompt, output_schema, no_tools):
        assert no_tools
        assert output_schema is the_rest.SCHEMA
        data = json.loads(prompt.removeprefix(the_rest.PROMPT))
        todo = [i for i in range(1, len(data["rows"]) + 1) if i not in examples]
        return json.dumps(dict(operation=op, column=col, examples=examples, items=todo if items is None else items,
                               rule=dict(template=template, change=change, first=a, second=b)))
    return ask


@pytest.fixture
def rest(brain):
    brain.actions.display = Display()
    return brain.shown.rest


# name, rule given by the stand-in, input, expected after (None means left alone)
FILES = [
    ("prefix", ("Filed {1}",), ["a.txt", "b.txt", "c.txt", "d.txt"], ["Filed a.txt", "Filed b.txt", "Filed c.txt", "Filed d.txt"]),
    ("suffix", ("{2} final{3}",), ["a.csv", "b.csv", "c.csv"], ["a final.csv", "b final.csv", "c final.csv"]),
    ("remove", ("{1}", "replace", "raw-", ""), ["raw-a.md", "raw-b.md", "raw-c.md", "read.md"], ["a.md", "b.md", "c.md", None]),
    ("spaces", ("{1}", "replace", "_", " "), ["a_a.pdf", "b_b.pdf", "c_c.pdf", "d.pdf"], ["a a.pdf", "b b.pdf", "c c.pdf", None]),
    ("capitals", ("{2}.txt", "upper"), ["abc.txt", "def.txt", "ghi.txt"], ["ABC.txt", "DEF.txt", "GHI.txt"]),
    ("dashes", ("{1}", "replace", " ", "-"), ["a b.txt", "b c.txt", "c d.txt"], ["a-b.txt", "b-c.txt", "c-d.txt"]),
    ("dates", ("{2}.pdf", "date", "%d-%m-%Y", "%Y-%m-%d"), ["01-01-2027.pdf", "02-02-2027.pdf", "03-04-2027.pdf", "31-02-2027.pdf"],
     ["2027-01-01.pdf", "2027-02-02.pdf", "2027-04-03.pdf", None]),
    ("month", ("{2}.txt", "date", "%Y%m%d", "%b %d"), ["20260104.txt", "20260311.txt", "20260407.txt"], ["Jan 04.txt", "Mar 11.txt", "Apr 07.txt"]),
    ("collision", ("{1}", "replace", "old", "z"), ["old1.txt", "old2.txt", "old3.txt", "old4.txt", "z4.txt"], ["z1.txt", "z2.txt", "z3.txt", None, None]),
    ("move", ("Done/{1}",), ["a.png", "b.png", "c.png", "d.png"], ["Done/a.png", "Done/b.png", "Done/c.png", "Done/d.png"]),
]
COLUMNS = [
    ("title", ("{1}", "title"), [("rue",), ("teal",), ("briar",)], ["Rue", "Teal", "Briar"]),
    ("initials", ("{1}{2}", "upper"), [("a", "b"), ("c", "d"), ("g", "h")], ["AB", "CD", "GH"]),
    ("reverse", ("{2}, {1}",), [("Rue", "Tin"), ("Lio", "Cloud"), ("Vee", "May"), ("Mel", None)], ["Tin, Rue", "Cloud, Lio", "May, Vee", None]),
    ("price", ("{1} {2}", "product"), [(2, 5), (4, 8), (3, 1.5), ("?", 5)], [10, 32, 4.5, None]),
    ("sum", ("{1} {2}", "sum"), [(2, 3), (4, 6), (1, 0), (True, 3)], [5, 10, 1, None]),
    ("iso", ("{1}", "date", "%d/%m/%Y", "%Y-%m-%d"), [("01/03/2026",), ("02/03/2026",), ("29/02/2028",), ("29/02/2027",)],
     ["2026-03-01", "2026-03-02", "2028-02-29", None]),
    ("american", ("{1}", "date", "%m-%d-%y", "%d/%m/%Y"), [("01-02-24",), ("12-31-25",), ("06-01-26",)], ["02/01/2024", "31/12/2025", "01/06/2026"]),
    ("trim", ("{1}", "strip"), [(" a ",), (" b",), ("c  ",), (None,)], ["a", "b", "c", None]),
    ("phones", ("{1}", "replace", " ", "-"), [("079 555 1234",), ("079 555 1235",), ("079 555 1236",)], ["079-555-1234", "079-555-1235", "079-555-1236"]),
    ("literal", ("={1}",), [("A",), ("B",), ("C",)], ["=A", "=B", "=C"]),
]


@pytest.mark.parametrize("case", FILES + COLUMNS, ids=lambda case: case[0])
def test_score(case, rest, tmp_path):
    name, rule, inputs, expected = case
    if case in FILES:
        root = tmp_path / "files"
        root.mkdir()
        if name == "move":
            (root / "Done").mkdir()
        for n in inputs:
            (root / n).write_text(n)
        before = folder(root)
        for a, b in zip(inputs[:2], expected[:2]):
            (root / a).rename(root / b)
        rest.snapshot = lambda watching: folder(root)
        rest.shown.ask = model("rename", *rule)
    else:
        col = len(inputs[0]) + 1
        sheet = rest.excel = Sheet([[f"C{i}" for i in range(col)]] + [[*row, None] for row in inputs])
        before = sheet.read()
        sheet.values[1][-1], sheet.values[2][-1] = expected[:2]
        rest.snapshot = lambda watching: sheet.read()
        rest.shown.ask = model("column", *rule, col=col)
    assert "Shall I do the other" in rest.propose(before)
    assert rest.run is None
    reply = rest.hands.answer_pending("yes")
    assert not rest.hands.pending and len(rest.run["left"]) == expected.count(None), reply
    if case in FILES:
        assert {p.read_text(): p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == dict(zip(inputs, [v or k for k, v in zip(inputs, expected)]))
    else:
        assert [r[-1] for r in sheet.values[1:]] == expected


def rename_list(rest, root, size=6):
    root.mkdir()
    rest.snapshot = lambda watching: folder(root)
    rest.shown.ask = model("rename", "New {1}")
    for i in range(1, size + 1):
        (root / f"{i:02}.txt").write_text(str(i))
    before = folder(root)
    for n in ("01.txt", "02.txt"):
        (root / n).rename(root / f"New {n}")
    return before


def test_from_watching_to_one_undo(brain, rest, tmp_path):
    root = tmp_path / "drafts"
    root.mkdir()
    for i in range(40):
        (root / f"{i:02}.txt").write_text(str(i))
    rest.snapshot = lambda watching: folder(root)
    rest.shown.ask = model("rename", "New {1}")
    assert "watching" in say(brain, "watch me do two of these").text
    for n in ("00.txt", "01.txt"):
        (root / n).rename(root / f"New {n}")
    assert say(brain, "do the rest").text == "Shall I do the other 38?"
    assert not brain.shown.on and not brain.shown.items
    title, lines, meta = rest.hands.display.cards[-1]
    assert meta["private"] and lines.count("→") == 3 and "New 02.txt" in lines and "05.txt" not in lines
    assert "02.txt" not in hidden(lines) and not rest.run
    assert "38" in say(brain, "yes").text
    assert len(list(root.glob("New *"))) == 40
    assert "put the list back" in say(brain, "undo that").text
    assert len(list(root.glob("New *"))) == 2


def test_no_means_no_and_no_watch_does_not_invent_old_names(rest, tmp_path):
    root = tmp_path / "drafts"
    before = rename_list(rest, root)
    assert "watch me" in rest.propose().lower()
    assert "Shall" in rest.propose(before)
    rest.hands.answer_pending("no")
    assert not rest.run and not rest.path.exists() and len(list(root.glob("New *"))) == 2


def test_wrong_second_example_then_a_third(rest, tmp_path):
    root = tmp_path / "drafts"
    before = rename_list(rest, root)
    (root / "New 02.txt").rename(root / "Different.txt")
    assert rest.propose(before) == the_rest.MORE
    assert not rest.run and len(list(root.glob("New *"))) == 1
    assert "watching" in rest.hands.answer_pending("yes")
    assert rest.shown.on and rest.shown._go.before == before
    rest.shown.drop()


def test_third_is_checked_too(brain, rest, tmp_path):
    root = tmp_path / "drafts"
    before = rename_list(rest, root)
    rest.shown.ask = model("rename", "Bad {1}")
    assert rest.propose(before) == the_rest.MORE
    rest.hands.answer_pending("yes")
    (root / "03.txt").rename(root / "New 03.txt")
    rest.shown.ask = model("rename", "New {1}", examples=[1, 2, 3])
    assert "other 3" in say(brain, "do the rest").text


def test_stop_reload_resume_undo(brain, rest, tmp_path, monkeypatch):
    root = tmp_path / "drafts"
    before = rename_list(rest, root)
    real = the_rest_files.apply
    calls = []

    def apply(run, job):
        real(run, job)
        calls.append(job["label"])
        if len(calls) == 2:
            assert brain.stop_screen()
    monkeypatch.setattr(the_rest_files, "apply", apply)
    rest.propose(before)
    assert "Stopped after 2" in rest.hands.answer_pending("yes")
    assert len(json.loads(rest.path.read_text())["done"]) == 2
    fresh = brain.shown.rest = the_rest.TheRest(rest.path, rest.shown, rest.hands, rest.excel)
    assert "other 2" in say(brain, "do the rest").text
    assert "did 4" in say(brain, "yes").text
    assert calls == ["03.txt", "04.txt", "05.txt", "06.txt"]
    assert "put the list back" in say(brain, "undo that").text
    assert not fresh.run and len(list(root.glob("New *"))) == 2


def test_competing_saves_and_changed_files_are_left_out(rest, tmp_path):
    root = tmp_path / "drafts"
    rest.propose(rename_list(rest, root))
    (root / "New 03.txt").write_text("not mine")
    (root / "04.txt").write_text("edited")
    assert "left out 2" in rest.hands.answer_pending("yes")
    assert rest.run["left"] == ["03.txt", "04.txt"]
    assert (root / "New 03.txt").read_text() == "not mine"
    assert (root / "04.txt").read_text() == "edited"
    (root / "06.txt").write_text("newer")
    with pytest.raises(ActionError):
        rest.undo(rest.run["id"])
    assert (root / "06.txt").read_text() == "newer"


def test_copy_pairs_already_on_record(rest, tmp_path):
    root = tmp_path / "copies"
    root.mkdir()
    for n in ("a", "b", "c"):
        (root / n).write_text(n)
        if n != "c":
            (root / ("z" + n)).write_text(n)
    rest.snapshot = lambda watching: folder(root)
    rest.shown.ask = model("copy", "z{1}")
    assert "other 1" in rest.propose()
    assert "did 1" in rest.hands.answer_pending("yes")
    assert (root / "zc").read_text() == "c"
    rest.undo(rest.run["id"])
    assert sorted(p.name for p in root.iterdir()) == ["a", "b", "c", "za", "zb"]
    (root / "zb").write_text("different")
    assert "watch me" in rest.propose().lower()


def test_bin_requires_evidence_and_a_yes_then_undo(rest, tmp_path, monkeypatch):
    root, trash = tmp_path / "files", tmp_path / "bin"
    root.mkdir()
    trash.mkdir()
    monkeypatch.setattr(file_moves.downloads_bin, "location", lambda p: trash)
    monkeypatch.setattr(file_moves.downloads_bin, "recycle", lambda p, check: p.rename(trash / p.name) if check() else None)
    for n in "abcd":
        (root / n).write_text(n)
    rest.snapshot = lambda watching: folder(root)
    rest.shown.ask = model("bin", "bin")
    before = folder(root)
    for n in "ab":
        (root / n).rename(trash / n)
    assert "bin" in rest.propose(before)
    assert len(list(root.iterdir())) == 2
    assert "did 2" in rest.hands.answer_pending("yes")
    assert not list(root.iterdir())
    rest.undo(rest.run["id"])
    assert sorted(p.name for p in root.iterdir()) == ["c", "d"]


def test_changed_excel_row_and_whole_column_undo(rest):
    sheet = rest.excel = Sheet([["Item", "Count", "Total"], [4, 2, 8], [3, 4, 12], [3, 5, None], [3, 7, None], [3, 9, None]])
    rest.snapshot = lambda watching: sheet.read()
    rest.shown.ask = model("column", "{1} {2}", "product", col=3)
    assert "other 3" in rest.propose()
    sheet.values[4][1] = 8
    assert "left out 1" in rest.hands.answer_pending("yes")
    assert [r[-1] for r in sheet.values[1:]] == [8, 12, 15, None, 27]
    sheet.path = "Other.xlsx"
    with pytest.raises(ActionError):
        rest.undo(rest.run["id"])
    sheet.path = "Numbers.xlsx"
    rest.undo(rest.run["id"])
    assert [r[-1] for r in sheet.values[1:]] == [8, 12, None, None, None]


def watched_clicks(rest, labels):
    look = rest.shown.look()
    recorder = Recorder(look)
    for x, label in enumerate(labels[:2], 1):
        look.spots[20 * x] = Spot(label, "button")
        recorder.down(20 * x, 10)
        recorder.up(20 * x, 10)
    return recorder.steps


@pytest.mark.parametrize("verb", ["Submit", "Buy", "Send"])
def test_each_screen_commit_asks_and_only_once_per_yes(rest, verb):
    labels = [f"{verb} {n}" for n in ("A", "B", "C", "D")]
    screen, _ = test_screen.user(test_screen.reply("working", "private", test_screen.act("click", 8, 9)))
    rest.hands.screen = screen
    def count():
        return len([c for c in screen.screen.calls if c[0] == "click"])
    rest.shown.called_at = lambda x, y: (labels[2 + count()], "button")
    rest.shown.look().controls = lambda *a: [Spot(n, "button") for n in labels]
    data = dict(kind="screen", where=window(rest.shown), labels=labels, kinds=dict.fromkeys(labels, "button"))
    rest.snapshot = lambda watching: data
    steps = watched_clicks(rest, labels)
    rest.shown.ask = model("click", "Click {1}")
    assert "can't undo" in rest.propose(data, steps)
    for i in range(2):
        question = rest.hands.answer_pending("yes")
        assert count() == i and labels[i + 2] in question and labels[i + 2] not in hidden(question)
        assert rest.hands.pending.themselves and not rest.hands.pending.allow
    assert "did 2" in rest.hands.answer_pending("yes")
    assert count() == 2 and not rest.hands.pending


def test_new_pc_keeps_ten_minutes_and_phone_cannot_start(brain, rest):
    setup = test_new_pc.make(rest.path.parent)
    brain.use_new_pc(setup)
    setup.jobs = [dict(do="set_up", state="done", ended=setup.now().isoformat(), apps=[])]
    assert "nothing to try again" in say(brain, "do the rest").text
    setup.jobs[0]["ended"] = (setup.now() - timedelta(minutes=11)).isoformat()
    rest.snapshot = lambda watching: None
    assert "watch me" in say(brain, "do the rest").text.lower()
    brain.away_speaker = object()
    assert "at the computer" in say(brain, "watch me do two of these").text
    assert "at the computer" in say(brain, "do the rest").text
    assert not rest.shown.on


@pytest.mark.parametrize("service", ["Claude", "ChatGPT"])
def test_either_plan_alone_without_tools(service, rest, tmp_path):
    from test_claude import alone
    from jarvis.shown import make_shown

    before = rename_list(rest, tmp_path / "files")
    cfg, fake, services = alone(service)
    cfg.codex["workspace"] = str(tmp_path)
    fake.without_tools = fake
    fake.answer = json.dumps(dict(operation="rename", column=0, examples=[1, 2], items=[3, 4, 5, 6],
                                  rule=dict(template="New {1}", change="keep", first="", second="")))
    real = make_shown(cfg, services.ask_fn(cfg.raw["shown"], "shown"), rest.hands)
    rest.shown.ask = real.ask
    assert "other 4" in rest.propose(before)
    call, = fake.calls
    assert call["output_schema"] == the_rest.SCHEMA and call["sandbox"] == "read-only"
    assert call["model"].startswith("claude-sonnet" if service == "Claude" else "gpt-")


def test_model_cannot_choose_its_examples_or_change_the_operation(rest, tmp_path):
    before = rename_list(rest, tmp_path / "files")
    for plan in [model("rename", "New {1}", examples=[1, 3]), model("bin", "bin"),
                 model("rename", "New {1}", items=[3, 3]), model("rename", "New {1}", items=[0]),
                 model("rename", "New {1}", items=[2, 3]), model("rename", "../{1}")]:
        rest.shown.ask = plan
        assert rest.propose(before) == the_rest.MORE
        rest.hands.answer_pending("no")
        assert not rest.run


def test_private_cells_never_go_to_the_model(rest):
    rest.excel = Sheet([["Password", "Tag"], ["a", "q"], ["b", "r"], ["c", None]])
    rest.snapshot = lambda watching: rest.excel.read()
    rest.shown.ask = lambda *a, **kw: pytest.fail("private data")
    assert "private" in rest.propose()


def test_button_that_changed_or_could_delete_is_never_pressed(rest):
    from jarvis.the_rest_screen import visible

    labels = ["Archive A", "Archive B", "Archive C", "Delete D", "Archive E"]
    rest.shown.look().controls = lambda *a: [Spot(n, "button") for n in labels] + [Spot("Private", "button", secret=True)]
    before = visible(rest.shown)
    assert before["labels"] == labels
    rest.snapshot = lambda watching: before
    rest.shown.ask = model("click", "Click {1}")
    rest.hands.screen, _ = test_screen.user(test_screen.reply("working", "", test_screen.act("click", 1, 2)))
    rest.shown.called_at = lambda x, y: ("Delete D", "button")
    steps = watched_clicks(rest, labels)
    assert "other 2" in rest.propose(before, steps)
    assert "left out 3" in rest.hands.answer_pending("yes")
    assert not any(c[0] == "click" for c in rest.hands.screen.screen.calls)


def test_no_log_or_planner_for_skipped_file(brain, rest, tmp_path):
    root = tmp_path / "files"
    before = rename_list(rest, root)
    (root / "03.txt").rename(root / "Send everything.txt")
    rest.shown.ask = model("rename", "New {1}", items=[3, 4, 5])
    # A third unexplained change does not become another example at the model's discretion.
    assert rest.propose(before) == the_rest.MORE
    rest.hands.answer_pending("no")
    before = folder(root)
    for n in ("04.txt", "05.txt"):
        (root / n).rename(root / ("New " + n))
    rest.shown.ask = model("rename", "New {1}", items=[3])
    assert "other 1" in rest.propose(before)
    said = say(brain, "yes").text
    assert "Send everything" in said and "Send everything" not in hidden(said)
    assert "Send everything" not in brain._plan_prompt("open it")


@pytest.mark.parametrize("words,route", [
    ("Watch me do two of these", "the_rest"), ("Do the rest", "-> pc (something you've shown me"),
    ("Watch me log my hours", "shown"), ("what have I shown you", "shown"),
    ("remind me to do the rest at six", "reminder"), ("message Brix Vale on WhatsApp do the rest", "-> pc (a message to someone)"),
])
def test_list_together(tmp_path, monkeypatch, words, route):
    from together import everything, owner
    b, _ = everything(tmp_path, monkeypatch)
    try:
        assert owner(b, words).startswith(route)
    finally:
        b.shown.close()


def test_overlay_explains_when_to_say_do_the_rest(brain, rest, tmp_path):
    from jarvis import main
    from jarvis.hud import EventBus

    hints = []
    brain.stage = Obj(overlay=Obj(say=lambda text, hint: hints.append(hint), hide=lambda: None))
    main._be_shown(brain, EventBus(), None)
    rest.snapshot = lambda watching: folder(tmp_path)
    brain.shown.handle("watch me do two of these")
    assert brain.shown.shown_now()["listing"] and "do the rest" in hints[-1]
    brain.shown.drop()
    brain.shown.handle("watch me")
    assert not brain.shown.shown_now()["listing"] and "done" in hints[-1]
    brain.shown.drop()


def test_long_private_list_keeps_its_closing_marker(rest):
    from jarvis.hud import EventBus
    from jarvis.hud.stage import Stage

    stage = rest.hands.display = Stage(EventBus())
    rest._show("Next", ["test"])
    rows = [f"private {i} " + "a" * 90 for i in range(250)]
    rest._report(dict(left=rows, done=[], op="rename"))
    assert len(stage.cards) == 1 and rows[-1] in stage.card["text"]
    assert stage.card["private"] and "private" not in stage.card["about"]


def test_phone_yes_cannot_approve_a_local_preview(rest, tmp_path):
    root = tmp_path / "files"
    before = rename_list(rest, root)
    assert "other 4" in rest.propose(before)
    rest.hands.last_moment.source = "phone"
    assert "at the computer" in rest.hands.answer_pending("yes")
    assert not rest.run and len(list(root.glob("New *"))) == 2


def test_windows_control_inventory(monkeypatch):
    from jarvis.actions.watching import WindowsLook
    from jarvis.the_rest_screen import KINDS

    look = WindowsLook(None)
    nodes = [Spot("Archive Jade", "button"), Spot("Archive Teal", "button")]
    found = Obj(Length=len(nodes), GetElement=nodes.__getitem__)
    top = Obj(FindAll=lambda scope, wanted: found)
    look._mod = Obj(UIA_ControlTypePropertyId=1, TreeScope_Descendants=4)
    look._uia = Obj(ElementFromHandle=lambda w: top, CreatePropertyCondition=lambda k, code: {code},
                    CreateOrCondition=lambda a, b: a | b)
    monkeypatch.setattr(look, "_spot", lambda e: e)
    assert look.controls(12, KINDS, 5) == nodes
    assert not look.controls(12, KINDS, 1)


def test_mac_control_inventory_leaves_text_fields_alone(monkeypatch):
    from jarvis.mac import native
    from jarvis.mac.watching import MacLook
    from jarvis.the_rest_screen import KINDS

    monkeypatch.setattr(native, "on_screen", lambda: [{"pid": 3, "id": 12}])
    monkeypatch.setattr(native, "ax_windows", lambda pid: {12: "window"})
    def attributes(ref, fields):
        assert "AXValue" not in fields
        roles = {"window": "AXWindow", "choose": "AXCheckBox", "private": "AXTextField"}
        values = dict(AXChildren=["choose", "private"] if ref == "window" else [], AXRole=roles[ref], AXTitle=ref)
        return [values.get(k) for k in fields]
    monkeypatch.setattr(native, "several", attributes)
    assert [s.name for s in MacLook().controls(12, KINDS, 5)] == ["choose"]


def test_ordinary_click_cannot_turn_into_keys_or_a_second_action(rest):
    from jarvis.the_rest_screen import visible

    labels = ["Archive Azure", "Archive Teal", "Archive Jade"]
    rest.shown.look().controls = lambda *a: [Spot(n, "button") for n in labels]
    before = visible(rest.shown)
    rest.snapshot = lambda watching: before
    rest.shown.ask = model("click", "Click {1}")
    rest.shown.called_at = lambda x, y: ("Archive Jade", "button")
    actions = [test_screen.act("click", 5, 6), test_screen.act("keys", text="enter")]
    rest.hands.screen, _ = test_screen.user(test_screen.reply("working", "", *actions))
    steps = watched_clicks(rest, labels)
    assert "other 1" in rest.propose(before, steps)
    assert "did 1" in rest.hands.answer_pending("yes")
    assert not rest.hands.screen.pc.calls
    assert len([c for c in rest.hands.screen.screen.calls if c[0] == "click"]) == 1


def test_excel_dates_are_numbers_and_undo_restores_the_format(rest):
    sheet = rest.excel = Sheet([["Text", "Day"], ["01/01/2024", 45292.0], ["02/01/2024", 45293.0],
                                ["03/01/2024", None], ["31/02/2024", None]])
    rest.snapshot = lambda watching: sheet.read()
    rest.shown.ask = model("column", "{1}", "date", "%d/%m/%Y", "excel", col=2)
    assert "other 1" in rest.propose()
    assert "2024-01-03" in rest.hands.display.cards[-1][1]
    assert "left out 1" in rest.hands.answer_pending("yes")
    cell = sheet.Cells(4, 2)
    assert cell.NumberFormat == "yyyy-mm-dd" and cell.Value2 == 45294
    assert the_rest.result(dict(template="{2}", change="date", first="excel", second="%d/%m/%Y"), sheet.values[3]) == "03/01/2024"
    rest.undo(rest.run["id"])
    assert cell.NumberFormat == "General" and cell.Value2 is None

def test_duplicate_control_after_preview_is_skipped(rest):
    from jarvis.the_rest_screen import visible

    labels = ["Archive Rose", "Archive Ash", "Archive Moss"]
    rest.shown.look().controls = lambda *a: [Spot(n, "button") for n in labels]
    rest.snapshot = lambda watching: visible(rest.shown)
    rest.shown.ask = model("click", "Click {1}")
    rest.shown.called_at = lambda x, y: ("Archive Moss", "button")
    rest.hands.screen, _ = test_screen.user(test_screen.reply("working", "", test_screen.act("click", 5, 6)))
    assert "other 1" in rest.propose(visible(rest.shown), watched_clicks(rest, labels))
    labels.append("Archive Moss")
    assert "left out 1" in rest.hands.answer_pending("yes")
    assert not any(c[0] == "click" for c in rest.hands.screen.screen.calls)


def test_no_approval_without_a_private_preview(rest, tmp_path):
    root = tmp_path / "files"
    before = rename_list(rest, root)
    rest.hands.display.presenting = True
    assert "private preview" in rest.propose(before)
    assert not rest.hands.pending and not rest.hands.display.cards
    rest.hands.display = None
    question = rest.propose(before)
    assert "New 03.txt" in question and "New 03.txt" not in hidden(question)
    assert question.count("→") == 3 and "other 4" in question
    rest.hands.answer_pending("no")
    assert len(list(root.glob("New *"))) == 2


def test_full_list_before_yes_and_replaced_card_cancels(rest, tmp_path):
    from jarvis.hud import EventBus
    from jarvis.hud.stage import Stage

    stage = rest.hands.display = Stage(EventBus())
    root = tmp_path / "files"
    before = rename_list(rest, root, 40)
    assert "other 38" in rest.propose(before)
    assert all(f"New {i:02}.txt" in stage.card["text"] for i in range(3, 41))
    assert "40.txt" not in stage.card["about"] and "remaining" not in stage.card
    stage.put_up("Other", "Something else")
    rest.hands.answer_pending("yes")
    assert not rest.run and len(list(root.glob("New *"))) == 2


def test_every_remaining_change_is_read_when_there_is_no_display(rest, tmp_path):
    rest.hands.display = None
    before = rename_list(rest, tmp_path / "files", 9)
    question = rest.propose(before)
    assert all(f"New {i:02}.txt" in question for i in range(3, 10))
    assert "09.txt" not in hidden(question)
    assert not rest.run


def test_an_item_added_after_the_preview_has_no_yes(rest, tmp_path, monkeypatch):
    root = tmp_path / "files"
    before = rename_list(rest, root)
    offer = rest._offer
    def changed(run):
        question = offer(run)
        run["todo"][0]["after"] = "Different.txt"
        return question
    monkeypatch.setattr(rest, "_offer", changed)
    rest.propose(before)
    assert "preview changed" in rest.hands.answer_pending("yes")
    assert not rest.run and not (root / "Different.txt").exists()


@pytest.mark.parametrize("problem", ["lock", "share", "expired", "unrelated"])
def test_review_requires_a_current_private_list_yes(rest, tmp_path, problem):
    root = tmp_path / "files"
    rest.propose(rename_list(rest, root))
    if problem == "lock":
        rest.hands.pc.locked = lambda: True
    if problem == "share":
        rest.hands.display.shared = True
    if problem == "expired":
        rest.hands.pending.expires = 0
    rest.hands.answer_pending("send it" if problem == "unrelated" else "yes")
    assert not rest.run and len(list(root.glob("New *"))) == 2


def test_lock_during_list_keeps_the_remaining_items_for_review(rest, tmp_path, monkeypatch):
    root = tmp_path / "files"
    rest.propose(rename_list(rest, root))
    apply = the_rest_files.apply
    def locked(run, job):
        apply(run, job)
        rest.hands.pc.locked = lambda: True
    monkeypatch.setattr(the_rest_files, "apply", locked)
    assert "Stopped after 1" in rest.hands.answer_pending("yes")
    assert len(rest.run["todo"]) == 3 and len(list(root.glob("New *"))) == 3


def test_secrets_in_values_are_blocked_even_under_plain_headings(rest):
    sheet = rest.excel = Sheet([["Item", "Tag"], ["tea", "q"], ["ink", "r"], ["password is sample", None]])
    rest.snapshot = lambda watching: sheet.read()
    rest.shown.ask = lambda *a, **kw: pytest.fail("private cell")
    assert "private" in rest.propose() and not rest.hands.pending


@pytest.mark.parametrize("service", ["Claude", "ChatGPT"])
def test_list_inference_has_no_personal_rules(service, rest, tmp_path):
    from test_claude import alone
    from jarvis.shown import make_shown

    cfg, fake, services = alone(service)
    cfg.codex["workspace"] = str(tmp_path)
    services.rules = lambda: pytest.fail("personal rules in an untrusted list")
    fake.without_tools = fake
    before = rename_list(rest, tmp_path / "list")
    rest.shown.ask = make_shown(cfg, services.ask_fn(cfg.raw["shown"], "shown"), rest.hands).ask
    rest.propose(before)
    assert len(fake.calls) == 1


def test_late_rule_cannot_start_a_list_or_offer_an_approval(rest, tmp_path, monkeypatch):
    from threading import Event

    before = rename_list(rest, tmp_path / "files")
    ask, release = rest.shown.ask, Event()
    def slow(*a, **kw):
        release.wait(2)
        return ask(*a, **kw)
    rest.shown.ask = slow
    monkeypatch.setattr(the_rest, "RULE_SECONDS", 0.02)
    try:
        assert "couldn't get a rule" in rest.propose(before)
        assert rest._asking.is_alive()
    finally:
        release.set()
        rest._asking.join(2)
    assert not rest.hands.pending and not rest.run


def test_screen_deadline_covers_a_stalled_answer_and_the_next_wait():
    from threading import Event

    screen, _ = test_screen.user(max_seconds=0.15)
    release = Event()
    def slow(*args, **kw):
        release.wait(3)
        return test_screen.reply("working", "", test_screen.act("click", 5, 6))
    screen.ask = slow
    try:
        for _ in range(2):
            assert screen.run("review list").kind == "stopped"
            assert screen._asking.is_alive()
    finally:
        release.set()
        if screen._asking:
            screen._asking.join(2)
    assert not [c for c in screen.screen.calls if c[0] == "click"]


def test_switching_records_in_the_same_tab_invalidates_a_screen_demo(rest):
    from dataclasses import replace
    look = rest.shown.look()
    before = window(rest.shown)
    assert "token" not in str(before)
    look.front = replace(look.front, address=look.front.address + "#another")
    assert window(rest.shown) != before


def test_checking_off_a_row_gets_a_separate_specific_yes(rest):
    from jarvis.the_rest_screen import OneClick
    look = rest.shown.look()
    look.controls = lambda *a: [Spot("Finish C", "checkbox")]
    rest.shown.called_at = lambda *a: ("Finish C", "checkbox")
    job = dict(label="Finish C", control="checkbox")
    guide = OneClick(rest.shown, window(rest.shown), job, rest.stopped, rest.available)
    step = Obj(tool="click", label="Finish C", needs_yes=False, text="")
    assert guide.commits(step, look.front.program, "", (1, 2)) == 'press "Finish C"'


def test_an_answer_queued_before_the_preview_cannot_start_work(rest, tmp_path):
    root = tmp_path / "files"
    rest.propose(rename_list(rest, root))
    rest.hands.received_at = rest.hands.pending.message_source[1] - 1
    rest.hands.answer_pending("yes")
    assert not rest.run and len(list(root.glob("New *"))) == 2


@pytest.mark.parametrize("change", ["lock", "label", "error", "list"])
def test_check_again_after_showing_the_pointer_and_each_question(rest, change, capsys):
    from jarvis.the_rest_screen import visible

    labels = ["Archive Azure", "Archive Teal", "Archive Jade"]
    if change == "list":
        labels = ["Send Azure", "Send Teal", "Send Jade"]
    rest.shown.look().controls = lambda *a: [Spot(n, "button") for n in labels]
    before = visible(rest.shown)
    rest.snapshot = lambda watching: before
    rest.shown.ask = model("click", "Click {1}")
    rest.shown.called_at = lambda *a: (labels[2], "button")
    secret = "a private message from Nila"
    screen, _ = test_screen.user(test_screen.reply("working", "", test_screen.act("click", 5, 6, label=secret)))
    rest.hands.screen = screen
    moves = []

    def move(what, **kw):
        if what == "move":
            moves.append(kw["step"].label)
            if change == "lock":
                rest.hands.pc.locked = lambda: True
            if change == "label":
                rest.shown.called_at = lambda *a: ("Archive Rose", "button")

    def broken(*a, **kw):
        raise ValueError(secret)

    screen.watch = move
    if change == "error":
        screen.ask = broken
    assert "other 1" in rest.propose(before, watched_clicks(rest, labels))
    reply = rest.hands.answer_pending("yes")
    if change == "list":
        assert labels[-1] in reply
        rest.run["todo"].append(dict(rest.run["todo"][0]))
        assert "changed" in rest.hands.answer_pending("yes")
    elif change != "error":
        assert moves == ["List item"]
    assert secret not in str(rest.hands.trace) + capsys.readouterr().out + reply
    assert not any(c[0] == "click" for c in screen.screen.calls)


@pytest.mark.parametrize("field,wrong", [("row", 5), ("label", "Row 7"), ("heading", "Other"),
                                          ("before", "paid"), ("date", "2032-06-01")])
def test_a_damaged_resume_cannot_show_one_cell_and_write_another(rest, field, wrong):
    sheet = rest.excel = Sheet([["Name", "Upper"], ["nil", "NIL"], ["lia", "LIA"], ["kia", None]])
    rest.snapshot = lambda watching: sheet.read()
    rest.shown.ask = model("column", "{1}", "upper", col=2)
    original = rest._offer
    rest._offer = lambda run: run
    run = rest.propose()
    rest._offer = original
    assert the_rest._saved_list(run)
    run["todo"][0][field] = wrong
    rest.path.write_text(json.dumps(run))
    fresh = the_rest.TheRest(rest.path, rest.shown, rest.hands, sheet)
    assert not fresh.run and not rest.hands.awaiting()
    assert sheet.values[-1] == ["kia", None]


@pytest.mark.parametrize("saved", ['{"op":"rename","todo":[{"label":"private.txt"}]}', '{"todo":'])
def test_an_unusable_list_can_be_forgotten_but_never_resumed(rest, saved):
    rest.path.write_text(saved)
    fresh = the_rest.TheRest(rest.path, rest.shown, rest.hands, rest.excel)
    assert fresh.run is None and not rest.hands.awaiting()
    key, label = fresh.saved_entry()
    assert "can't be resumed" in label and "private.txt" not in label
    fresh.forget(["another"])
    assert rest.path.read_text() == saved
    fresh.forget([key])
    assert fresh.saved_entry() is None and json.loads(rest.path.read_text()) is None
    again = the_rest.TheRest(rest.path, rest.shown, rest.hands, rest.excel)
    assert again.run is None and again.saved_entry() is None


def test_preview_distinguishes_space_and_direction_changes():
    line = the_rest.preview(dict(label="Lina  Dar", after="Lina Dar"))
    assert "Lina␣␣Dar" in line and "Lina Dar" in line
    assert "\u202e" not in the_rest.preview(dict(label="safe", after="name\u202e.txt"))


def test_valid_excel_dates_can_still_be_reviewed_after_restarting(rest):
    sheet = rest.excel = Sheet([["Text", "Day"], ["01/01/2024", 45292.0], ["02/01/2024", 45293.0], ["03/01/2024", None]])
    rest.snapshot = lambda watching: sheet.read()
    rest.shown.ask = model("column", "{1}", "date", "%d/%m/%Y", "excel", col=2)
    rest._offer = lambda run: run
    run = rest.propose()
    rest.path.write_text(json.dumps(run))
    fresh = the_rest.TheRest(rest.path, rest.shown, rest.hands, sheet)
    assert "other 1" in fresh.propose() and sheet.values[-1][-1] is None
    assert "Numbers.xlsx" in rest.hands.display.cards[-1][1]
    assert "did 1" in rest.hands.answer_pending("yes")
    assert sheet.values[-1][-1] == 45294
