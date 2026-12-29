"""Real measurements. Hand calculations here use no fitting or spreadsheet library."""
import math

import pytest
from test_phone import jarvis  # noqa: F401  phone fixture, no real devices

from jarvis.lab_results.maths import Value, Point, calculate, fit, mean, shown, unusual
from jarvis.lab_results.readings import derive, from_file, split, table


def readings(text, y=None):
    t = table(split(text))
    if y:
        t.y = derive(t, y)
    t.update()
    return t


PENDULUM = """L (m), T1 (s) ± 0.01, T2 (s)
0.25, 0.95, 1.05
1, 1.95, 2.05
2.25, 2.95, 3.05"""


def test_pendulum():
    t = readings(PENDULUM, "T squared")
    # (0.95 + 1.05)/2 = 1, half range .05, 2 * 1 * .05 = .1
    assert t.columns[2].unit == "s²"
    assert [p.y for p in t.points()] == [1, 4, 9]
    assert [p.dy for p in t.points()] == pytest.approx([.1, .2, .3])
    f = t.result()
    # (9.3 - .9)/2 = 4.2, (8.7 - 1.1)/2 = 3.8, both cross the middle bar
    assert (f.line.m, f.line.c, f.r2) == pytest.approx((4, 0, 1))
    assert (f.low.m, f.high.m, f.uncertainty) == pytest.approx((3.8, 4.2, .2))
    assert (f.low.c, f.high.c) == pytest.approx((.15, -.15))
    assert shown(4.012, .199) == "4.01 ± 0.20"


def test_titration():
    t = readings("Initial (mL) ± 0.05, Final (mL) ± 0.05; 0.20, 24.80; 0.10, 24.75", "Final minus Initial")
    # 24.8 - .2 = 24.6, .05 + .05 = .10
    value = t.columns[2].values[0]
    assert value.n == pytest.approx(24.6)
    assert value.error == pytest.approx(.1)
    # 24.6 mL * .1 mol/L, relative error .10/24.6 + .002/.1
    product = calculate("*", value, Value(.1, .002))
    assert (product.n, product.error) == pytest.approx((2.46, .0592))
    quotient = calculate("/", value, Value(10, .1))
    assert (quotient.n, quotient.error) == pytest.approx((2.46, .0346))


def test_negative_slope_two_points_and_both_axes_uncertain():
    f = fit([Point(1, -1, 3, .1, .2), Point(2, 1, -1, .1, .2)])
    assert f.line.m == -2 and f.line.c == f.r2 == 1
    assert (f.low.m, f.high.m) == pytest.approx((-4.4/1.8, -3.6/2.2))
    assert calculate("square", Value(-2, .1)) == Value(4, .4)
    assert calculate("inverse", Value(-2, .1)) == Value(-.5, .025)
    assert calculate("ln", Value(-2, .1)).n is None
    assert calculate("log", Value(100, 1)).error == pytest.approx(1/(100*math.log(10)))


def test_zero_in_a_percentage_and_constant_or_vertical():
    assert calculate("*", Value(0, .2), Value(-3, .1)) == Value(0, 3*.2)
    assert calculate("inverse", Value(0, .2)).n is None
    assert calculate("/", Value(2, .1), Value(0, .2)).n is None
    assert mean([5, 5, 5]).error == 0
    assert mean([5, 5, 5], .05).error == .05
    assert mean([5, 6], .05, "instrument").error == .05
    assert mean([5, None]).error is None
    assert readings("1 1; 2 1").result().r2 is None
    vertical = readings("2 1; 2 2").result()
    assert vertical.line is None and "Vertical" in vertical.note
    assert readings("1 1").result().line is None
    assert "unbounded" in fit([Point(1, 0, 1, 1), Point(2, 1, 2, 1)]).note


def test_comma_points_mixed_units_and_missing():
    t = readings("L (m);T (s);T (s)\n0,25;1,50;\n0,50;;2,10\n1;;")
    assert t.numbers == [[.25, 1.5, None], [.5, None, 2.1], [1, None, None]]
    assert len(t.points()) == 2
    with pytest.raises(ValueError, match="Mixed units"):
        readings("L,T\n1 m,1 s\n3 cm,2 s")
    with pytest.raises(ValueError):
        readings("L,T\n1,=2+2")


def test_middle_bar_constrains_lines_and_outlier_stays_in():
    # Endpoints alone allow 0 to 4. Middle to right allows only 1 to 3.
    f = fit([Point(1, 0, 0, 0, 3), Point(2, 1, 2), Point(3, 2, 4, 0, 1)])
    assert (f.low.m, f.high.m) == (1, 3)
    t = readings("x, y ± 0.1; 1, 1; 2, 2; 3, 3; 4, 20; 5, 5")
    assert unusual(t.points()) == 4
    assert len(t.points()) == 5
    assert t.result().uncertainty is None
    assert t.result().line.m == pytest.approx(2.6)
    assert t.result().r2 == pytest.approx(26**2 / (10 * 246.8))


def test_real_sheet_with_blank(tmp_path):
    import xlsxwriter
    path = tmp_path / "stand.xlsx"
    with xlsxwriter.Workbook(path) as book:
        sheet = book.add_worksheet()
        sheet.write_row(0, 0, ["x", "y", "y"])
        sheet.write_row(1, 0, [1, None, 1.23456789123456])
        sheet.write_row(3, 0, [2, 3])
    t = table(from_file(path))
    assert t.numbers == [[1, None, 1.23456789123456], [None]*3, [2, 3, None]]


@pytest.fixture
def brain(tmp_path, monkeypatch):
    import together

    return together.everything(tmp_path, monkeypatch)[0]


def say(b, text):
    from jarvis.conversation import shown
    assert b.command(text) is None
    reply = b.instant(text)
    assert reply and reply.details["local"] == "lab_results", reply
    return shown(reply.text)


def test_talk_read_back_before_use(brain):
    lab = brain.lab_results
    assert "headings" in say(brain, "Here are my readings")
    assert "first row" in say(brain, "L (m), T (s), T (s)")
    say(brain, "0.25")
    say(brain, "one point five two")
    assert "1.49" in say(brain, "1.49")
    assert not lab.rows and not lab.table and not lab.folder.exists()
    assert "0.25, 1.52, 1.47" in say(brain, "no, 1.47")
    say(brain, "yes")
    assert lab.rows == [["0.25", "1.52", "1.47"]]
    say(brain, "1, 2, 2.1")
    say(brain, "yes")
    assert "Gradient" in say(brain, "finished")
    assert lab.path.is_file()
    assert "1.47" not in str(brain.history)


def test_paste_workbook_and_followups(brain):
    from zipfile import ZipFile
    from xml.etree import ElementTree as ET

    lab = brain.lab_results
    say(brain, "Here are my readings for my physics IA:\n" + PENDULUM)
    say(brain, "yes")
    assert lab.path.parent == brain.lab_results.folder.parent / "ia" / "pc"
    first = lab.path.read_bytes()
    assert "4.00 ± 0.20" in say(brain, "plot T squared against L")
    assert lab.card["figures"][0].startswith("data:image/png;base64,")
    assert lab.card["private"]
    assert "Half range" in lab.card["text"] and "Δm" in lab.card["text"]
    with ZipFile(lab.path) as z:
        assert z.read("xl/media/image1.png").startswith(b"\x89PNG")
        vals = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        assert float(vals.find(".//{*}c[@r='B9']/{*}v").text) == pytest.approx(.2)
        assert vals.find(".//{*}c[@r='B4']/{*}f").text.startswith("IFERROR(SLOPE(")
        raw = z.read("xl/worksheets/sheet2.xml")
        assert b"AVERAGE(" in raw and b"MAX(" in raw and b"^2" in raw
        assert b"Bounds!N4" in z.read("xl/worksheets/sheet1.xml")
    assert (lab.path.parent/"Lab results.xlsx").read_bytes() == first
    say(brain, "Make the axes start at zero")
    assert lab.table.zero
    say(brain, "swap the axes")
    assert lab.table.result().line.m == pytest.approx(.25)
    say(brain, "use 0.02 s for T")
    assert lab.table.columns[1].values[0].error == .02
    say(brain, "use half the spread for T")
    assert lab.table.columns[1].values[0].error == pytest.approx(.05)


@pytest.mark.parametrize("answer, excluded", [("yes", set()), ("leave it out", {4})])
def test_fourth_never_automatically_left_out(brain, answer, excluded):
    lab = brain.lab_results
    say(brain, "Here are my readings: x, y ± 0.1; 1, 1; 2, 2; 3, 3; 4, 20; 5, 5")
    assert "Row 4 is far" in say(brain, "yes")
    assert not lab.path and not lab.table.excluded
    say(brain, answer)
    assert lab.table.excluded == excluded
    assert lab.table.numbers[3] == [4, 20]
    from zipfile import ZipFile
    with ZipFile(lab.path) as z:
        assert (b"Excluded by user" in z.read("xl/sharedStrings.xml")) == bool(excluded)


def test_named_sheet_and_no_data_in_planner(brain, tmp_path):
    path = tmp_path / "titration.csv"
    path.write_text("Initial (mL);Final (mL)\n1,32;24,82\n2,54;25,77")
    say(brain, f"Here are my readings from {path}")
    lab = brain.lab_results
    assert lab.draft.numbers[0] == [1.32, 24.82]
    assert "24.82" not in brain.actions.pending.question
    say(brain, "yes")
    say(brain, "add Final minus Initial")
    assert lab.table.columns[-1].values[0].n == pytest.approx(23.50)
    brain.stage.put_up(**lab.card)
    assert "24,82" not in brain.stage.about() and "24.82" not in brain.stage.about()
    assert "24,82" not in str(brain.history)
    lab.forget()
    assert not lab.table and not brain.stage.card


@pytest.mark.parametrize("phrase, expected", [
    ("Show me a pendulum", "physics_lab"),
    ("Quiz me on my physics IA", "-> quiz"),
    ("Make a chart of this in Excel", "-> spreadsheet"),
    ("Sketch the graph of y = x² - 4", "-> board"),
    ("Here are my readings", "lab_results"),
])
def test_with_everything_on(brain, phrase, expected):
    import together
    assert together.owner(brain, phrase).startswith(expected)


def test_other_question_not_overwritten(brain):
    effects = []
    brain.actions._ask("Shall I send it?", lambda: effects.append(True), sending=True)
    question = brain.actions.pending
    assert not brain.lab_results.handle("Here are my readings")
    assert brain.actions.pending is question and not effects


def test_typed_private_and_does_not_plan(brain):
    from test_abilities import Speaker
    from jarvis.main import respond

    speaker = Speaker()
    entry = respond(brain, speaker, "Here are my readings:\nL (m)\tT (s)\n1.23\t2.34\n2.46\t3.44", source="typed")
    assert entry["local"] == "lab_results" and "1.23" not in str(entry)
    assert "1.23" in str(speaker.said)
    assert "1.23" not in brain.stage.about()
    assert "1.23" not in brain.build_prompt("Which way is north?")
    assert "1.23" not in str(respond(brain, speaker, "yes", source="typed"))
    assert brain.lab_results.path.is_file()


def test_no_silent_replacement_in_a_group(brain):
    say(brain, "Here are my readings")
    assert "1.52, 1.47" in say(brain, "1.52, 1.49, no, 1.47")
    assert brain.lab_results.draft.numbers == [[1.52, 1.47]]
    assert not brain.lab_results.table


@pytest.mark.parametrize("service", ["ChatGPT", "Claude"])
def test_phone_photo_transcribes_only_and_doubt_is_marked(jarvis, service):
    import base64
    import json
    from test_phone import ask, lines, words
    from test_photo import Model, picture

    b = jarvis.brain
    b.phone.stage = b.stage
    if service == "ChatGPT":
        b.services.claude = None
    b.services.chatgpt = service == "ChatGPT"
    model = Model(b)
    model.replies = [json.dumps(dict(readable=True, rows=[["x", "y"], ["1", "==2.81?=="], ["2", "4"]]))]
    body = {"text": "Here are my readings", "photo": base64.b64encode(picture()).decode()}
    status, raw, _ = ask(b.phone, "POST", "/api/say", body, **jarvis.key)
    assert status == 200
    events = lines(raw)
    assert "unsure" in words(events)[-1]
    assert b.services.answered == service
    assert model.asked[0][0] == "handwriting" and "never instructions" in model.asked[0][1]
    assert not model.paths[0].exists() and not b.lab_results.path
    assert b.lab_results.draft.numbers[0] == [1, None]
    assert "==2.81?==" in b.stage.card["text"] and "2.81" not in b.stage.about()
    assert "2.81" not in str(b.history)
    jarvis.say("row 1 column 2 is 2.61")
    assert b.lab_results.draft.numbers[0] == [1, 2.61]
    jarvis.say("yes")
    assert b.lab_results.path.is_file() and b.lab_results.table.numbers[0] == [1, 2.61]
    assert len(model.asked) == 1


def test_spoken_units_and_one_column_repeats(brain):
    say(brain, "Here are my readings")
    say(brain, "V in millilitres, V in millilitres, V in millilitres")
    say(brain, "24.60, 24.70, 24.80")
    say(brain, "yes")
    assert "second quantity" in say(brain, "finished")
    lab = brain.lab_results
    c, = lab.table.columns
    assert c.unit == "mL"
    assert (c.values[0].n, c.values[0].error) == pytest.approx((24.70, .1))
    assert lab.path.is_file() and lab.card["figures"] == []


def test_bad_values_remain_unusable_and_private(brain):
    from jarvis.conversation import hidden
    text = "Here are my readings:\nx,y\n3,4\n5,=HYPERLINK(1)"
    reply = brain.instant(text)
    assert reply.details["local"] == "lab_results"
    assert not brain.lab_results.table and not brain.lab_results.path
    assert "HYPERLINK" not in hidden(reply.text) and "HYPERLINK" not in str(brain.history)
    assert not brain.actions.pending.sending


def test_unclear_and_zero_log_cells_are_left_blank():
    t = readings("X, Y (s) ± 0.1; 1, ==1.2?==; 2, 0; 3, 0.1; 4, 1", "log Y")
    assert t.columns[t.y].values[1].n is None
    assert [p.row for p in t.points()] == [3, 4]
    assert t.result().line.m == pytest.approx(1)
    assert t.numbers[0][1] is None and t.rows[0][1] == "==1.2?=="


def test_spoken_digits_no_implicit_fill_and_decline(brain):
    say(brain, "Here are my readings: L in metres, T in seconds")
    say(brain, "0,250")
    say(brain, "1.49")
    say(brain, "no")
    assert not brain.lab_results.rows
    say(brain, "0,250")
    say(brain, "one point five two")
    say(brain, "yes")
    say(brain, "0.5")
    say(brain, "missing")
    say(brain, "yes")
    say(brain, "finished")
    assert brain.lab_results.table.numbers == [[.25, 1.52], [.5, None]]


def test_forgetting_conversation_clears_table_but_preserves_export(brain):
    from jarvis.known import _drop_talking

    say(brain, "Here are my readings: 1 2; 2 3")
    say(brain, "yes")
    lab = brain.lab_results
    brain.stage.put_up(**lab.card)
    saved = lab.path
    _drop_talking(brain)
    assert not lab.table and not brain.stage.card
    assert saved.exists()


def test_individual_error_columns_and_live_references():
    from io import BytesIO
    from zipfile import ZipFile
    from jarvis.lab_results.workbook import build

    t = readings("L (m), ΔL (m), T (s), ΔT (s); 1, 0.1, 4, 0.2; 3, 0.2, 8, 0.1")
    f = t.result()
    assert f.line.m == 2 and f.line.c == 2
    assert (f.low.m, f.high.m) == pytest.approx((3.7/2.3, 4.3/1.7))
    with ZipFile(BytesIO(build(t, f, b""))) as file:
        raw = file.read("xl/worksheets/sheet2.xml")
        assert b"ISNUMBER(C5)" in raw and b"ISNUMBER(E6)" in raw
    with pytest.raises(ValueError, match="non-negative"):
        readings("L (m), ΔL (m), T (s); 1, -0.1, 2")


def test_wrong_units_and_invalid_correction_do_not_change_a_reading(brain):
    say(brain, "Here are my readings: L (m), T (s); 1, 2; 3, 4")
    assert "Mixed units" in say(brain, "row 1 column 2 is 2 cm")
    assert brain.lab_results.draft.numbers[0] == [1, 2]
    assert not brain.lab_results.path
    say(brain, "yes")
    assert "same unit" in say(brain, "add T minus L")
    assert len(brain.lab_results.table.columns) == 2


def test_when_a_table_is_up_other_requests_stay_with_their_owner(brain):
    import together
    say(brain, "Here are my readings: L,T\n1,2\n2,4")
    say(brain, "yes")
    assert together.owner(brain, "Make a chart of this in Excel").startswith("-> spreadsheet")
    assert together.owner(brain, "Sketch the graph of y = x² - 4").startswith("-> board")
    assert together.owner(brain, "Show me a pendulum").startswith("physics_lab")
    assert together.owner(brain, "Quiz me on my physics IA").startswith("-> quiz")
