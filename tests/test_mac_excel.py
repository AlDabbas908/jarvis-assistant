"""Run through osa(), replacing only the OS process and the front window."""
import json
from types import SimpleNamespace as Box

import pytest
import together
from test_excel_totals import DATA, FORMULAS, HEAD, ROWS, office
from test_spreadsheet import params

from jarvis import mac
from jarvis.actions.pc import ActionError
from jarvis.conversation import hidden
from jarvis.mac import native
from jarvis.mac.excel import MacExcel
from jarvis.spreadsheet import Spreadsheet, plan


def cells(rows):
    return [[v if v is not None else "" for v in row] for row in rows]


def unquote(grid):
    return [[v.removeprefix("'") if isinstance(v, str) else v for v in row] for row in grid]


class Mac:
    """Two workbooks are open. The visible one supplies matrices, including formula results."""
    error = deny = broken_sum = False
    path = "/Volumes/Example/Prices.xlsx"
    active = "Fruit"
    front = "Microsoft Excel"
    top = left = 1
    start = 1
    height = None
    structured = ""
    total_at = 0

    def __init__(self, monkeypatch):
        self.rows, self.formulas = cells(ROWS), cells(FORMULAS)
        self.calls, self.writes, self.states = [], [], {}
        self.excel = MacExcel(None)
        monkeypatch.setattr(native, "on_screen", self.windows)
        monkeypatch.setattr(mac, "subprocess", Box(run=self.run, TimeoutExpired=mac.subprocess.TimeoutExpired))

    def windows(self):
        return [dict(pid=8, id=17, app=self.front), dict(pid=8, id=23, app="Microsoft Excel")]

    def run(self, argv, input, **kw):
        program, option, source, verb, op = argv
        assert [program, option] == ["osascript", "-e"] and kw["capture_output"] and kw["text"]
        assert "fileHandleWithStandardInput" in source and "Microsoft Excel" in source
        assert "System Events" not in source and "do shell script" not in source
        packet = json.loads(input)
        self.calls.append((verb, op, packet, source))
        if self.deny:
            return Box(returncode=1, stderr="Not authorized to send Apple events to Microsoft Excel. (-1743)")
        if self.error and (self.error[0] == verb or self.error[0] == "*"):
            answer = self.error[1]
        else:
            answer = self.respond(verb, op, packet)
        return Box(returncode=0, stdout=answer if isinstance(answer, str) else json.dumps(answer))

    def respond(self, verb, op, packet):
        if op == "read":
            tab = [self.active, self.top, self.left, self.height or len(self.rows), self.start,
                   self.rows, self.formulas, self.structured, self.total_at, int(bool(self.structured))]
            return [self.path, self.active, [tab]]
        path, active, sheet, area, arg, expected, structured = packet
        if path != self.path or active != self.active or sheet != self.active:
            return "changed"
        if op == "verify":
            if self.broken_sum:
                self.rows[-1][1] = 13 if self.rows[1][1] == 8 else 999
            return [self.rows, self.formulas]
        if op in ("sort", "duplicates"):
            state = [self.rows[1:-1], self.formulas[1:-1]]
        elif op == "dates":
            state = self.states.setdefault(op, [[[45293], [45294]], [[45293], [45294]], "General"])
        elif op in ("column", "total"):
            empty = [[""]] * (len(self.rows) - 1 if op == "column" else 1)
            state = self.states.setdefault(op, [empty, empty])
        else:
            state = self.states.setdefault(op, {"bold": [False], "format": ["General"]}.get(op, []))
        if verb == "inspect":
            return state
        assert verb in ("apply", "restore")
        if expected != state:
            return "changed"
        self.writes.append((op, area, arg))
        back = verb == "restore"
        if op in ("sort", "duplicates"):
            self.rows[1:-1] = unquote(arg)
            self.formulas[1:-1] = unquote(arg)
        elif op == "dates":
            self.states[op] = [arg[0], arg[0], arg[1]]
        elif op in ("bold", "format"):
            self.states[op] = [arg]
        elif op == "filter":
            self.states[op] = [] if back else [area, arg]
        elif op == "chart":
            self.states[op] = [] if back else [arg]
        elif back:
            self.states.pop(op)
        elif op == "column":
            title = [arg[2].removeprefix("'")]
            self.states[op] = [[title] + [[4]] * (len(self.rows) - 2), [title] + [[arg[3]]] * (len(self.rows) - 2)]
        else:
            self.states[op] = [[[13]], [[arg]]]
        return ["done", self.respond("inspect", op, packet)]

    def change(self, op="sort", **kw):
        tables = self.excel.read(False)
        t = tables[0]
        raw = params(**(kw or dict(column="Price", option="asc")))
        return self.excel.change(tables, op, [plan(op, raw, t.records, t.first - 1, t.left)], False)


@pytest.fixture
def book(monkeypatch):
    return Mac(monkeypatch)


def test_platform_switch_and_real_phrases(book, tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    monkeypatch.setattr(mac, "IS_MAC", True)
    b.spreadsheet = Spreadsheet(b)
    assert isinstance(b.spreadsheet.excel, MacExcel)
    for text in ("add a column with the average", "sort this by price", "make the header bold", "how much is that in total?"):
        assert together.owner(b, text).startswith("-> spreadsheet"), text
    for text in ("make this bold in Word", "sort my inbox", "how much is my shopping?", "make a spreadsheet for a trip"):
        assert not together.owner(b, text).startswith("-> spreadsheet")
    def ask(route, chosen, prompt, **kw):
        assert kw["no_tools"] and kw["sandbox"] == "read-only" and '"rows": 3' in prompt
        return Box(text=params(formula="SUM({Price})"))
    b.services.ask = ask
    result = b.answer("How much is that in total?").text
    assert "13" in result and "13" not in hidden(result)
    assert "Shall I" in b.answer("Make the header bold").text and not book.writes
    assert "total row" in b.instant("yes").text
    assert book.writes == [("bold", "A1:B1", True)]
    book.rows[0][0] = "Later heading"
    assert "put Excel back" in b.instant("undo that").text
    assert book.writes[-1] == ("bold", "A1:B1", False) and book.rows[0][0] == "Later heading"


@pytest.mark.parametrize("op,fields,area", [
    ("sort", dict(column="Price", option="asc"), "A2:B4"),
    ("format", dict(column="Price", option="currency"), "B2:B4"),
    ("filter", dict(column="Price", option=">3"), "A1:B4"),
    ("chart", dict(option="line"), "A1:B4"),
    ("column", dict(name="Mean", formula="AVERAGE({all Price})"), "C1:C4"),
    ("total", dict(column="Price", formula="SUM({Price})"), "B5"),
    ("dates", dict(column="Price"), "B2:B3"),
    ("duplicates", {}, "A2:B5"),
])
def test_edit_and_one_undo(book, op, fields, area):
    if op == "total":
        book.rows.pop()
        book.formulas.pop()
    if op == "dates":
        book.rows = book.formulas = cells((HEAD, ("Fig", 45293), ("Pear", 45294)))
    if op == "duplicates":
        book.rows.insert(1, list(DATA[0]))
        book.formulas.insert(1, list(DATA[0]))
        book.rows[-1][1] = book.formulas[-1][1] = 21
    old = cells(book.rows)
    ticket = book.change(op, **fields)
    assert book.writes[0][:2] == (op, area)
    if op == "column":
        assert book.writes[0][2] == ["C1", "C2:C4", "'Mean", "=AVERAGE(R2C2:R4C2)"]
        assert "formula r1c1" in next(s for v, _, _, s in book.calls if v == "apply")
    if op == "duplicates":
        assert book.rows[-2] == ["", ""] and book.rows[-1][0] == "Total"
    if op == "sort":
        assert book.rows[1][1] == 2 and book.formulas[-1] == list(FORMULAS[-1])
    book.excel.undo(ticket)
    assert book.rows == old and not book.excel.copies and len(book.writes) == 2


def test_5000_rows_one_bulk_read_and_untrusted_text(book):
    hostile = '=SUM(5,5)\n" & do shell script "hello"\t079 555 1234'
    book.rows = cells((HEAD, *((hostile, i) for i in range(5000, 0, -1)), ("Total", 12502500)))
    book.formulas = cells(book.rows)
    book.formulas[-1][1] = "=SUM(B2:B5001)"
    assert len(book.excel.read(False)[0].data) == 5000
    assert len(book.calls) == 1 and "value of rg" in book.calls[0][3]
    ticket = book.change()
    assert book.writes[0][2][0] == ["'" + hostile, 1]
    assert all("079 555" not in s and "Prices.xlsx" not in s for _, _, _, s in book.calls)
    book.excel.undo(ticket)
    assert book.rows[1] == [hostile, 5000]


def test_different_active_book_before_yes_and_undo(book):
    tables = book.excel.read(False)
    path = book.path
    book.path = "/Volumes/Example/Other.xlsx"
    with pytest.raises(ActionError, match="changed"):
        book.excel.change(tables, "bold", [()], False)
    assert not book.writes
    book.path = path
    ticket = book.change()
    book.path = "/Volumes/Example/Other.xlsx"
    with pytest.raises(ActionError, match="changed"):
        book.excel.undo(ticket)
    assert len(book.writes) == 1


def test_do_not_undo_over_later_typing(book):
    ticket = book.change()
    book.rows[1][1] = 42
    with pytest.raises(ActionError, match="changed"):
        book.excel.undo(ticket)
    assert book.rows[1][1] == 42 and len(book.writes) == 1
    assert ticket in book.excel.copies


def test_total_mismatch_rolls_back(book):
    book.broken_sum = True
    with pytest.raises(ActionError, match="put the table back"):
        book.change()
    assert book.rows == cells(ROWS) and not book.excel.copies


def test_permission_and_missing_workbook(book):
    book.front = "Numbers"
    with pytest.raises(ActionError, match="Numbers"):
        book.excel.read(False)
    assert not book.calls
    book.front = "Microsoft Excel"
    book.path = "Book1"
    with pytest.raises(ActionError, match="saved workbook"):
        book.excel.read(False)
    book.deny = True
    with pytest.raises(ActionError, match="Microsoft Excel.*System Settings.*Automation"):
        book.excel.read(False)


@pytest.mark.parametrize("error,match", [("protected", "protected"), ("busy", "editing"), ("hidden", "visible"), ("filtered", "filter"),
                                           ("comments", "comments"), ("colours", "colours"), ("formulas", "formulas"),
                                           ("merged", "merged"), ("grouped", "sheet tab"), ("readonly", "writable")])
def test_refuse_before_any_change(book, error, match):
    book.error = "inspect", error
    with pytest.raises(ActionError, match=match):
        book.change()
    assert not book.writes


def test_ambiguous_total_and_local_only(book, tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    s = together.excel_in_front(b, book.excel)
    book.formulas[-1][1] = 13
    book.rows[0][0] = book.formulas[0][0] = "Customer"
    assert "Is row 5" in s.handle("sort this by price", lambda *a: params(column="Price", option="asc"))
    assert "Shall I" in b.instant("yes").text and not book.writes
    b.away_speaker = Box(computer=False)
    assert "computer" in b.actions.pending.run() and not book.writes


def test_windows_bold_header_is_reversible():
    o = office()
    font = Box(Bold=False)
    area = o.sheet.Range
    def ranges(a, b):
        r = area(a, b)
        if b == (1, 2):
            r.Font = font
        return r
    o.sheet.Range = ranges
    ticket = o.change(o.read(False), "bold", [()], False)
    assert font.Bold is True
    o.undo(ticket)
    assert font.Bold is False


@pytest.mark.parametrize("only", ["chatgpt", "claude"])
def test_one_signed_in_model_and_no_tools(book, tmp_path, monkeypatch, only):
    import test_claude
    from jarvis.services import CHATGPT, CLAUDE

    b, _ = together.everything(tmp_path, monkeypatch)
    together.excel_in_front(b, book.excel)
    _, fake, b.services = test_claude.alone(CLAUDE if only == "claude" else CHATGPT)
    fake.without_tools = fake
    fake.answer = params(name="Mean", formula="AVERAGE({all Price})")
    assert "Shall I" in b.answer("Add a column with the average").text
    assert len(fake.calls) == 1 and fake.calls[0]["sandbox"] == "read-only" and fake.calls[0]["output_schema"]
    assert not book.writes
    assert "Done in Excel" in b.instant("yes").text
    assert book.writes[0][2][-1] == "=AVERAGE(R2C2:R4C2)"
    b.services.close()


def test_gap_and_totals_in_an_offset_region(book):
    book.top = book.start = 10
    book.left = 27
    book.height = 4
    book.rows.insert(4, ["", ""])
    book.formulas.insert(4, ["", ""])
    book.formulas[-1][1] = "=SUM(AB11:AB13)"
    t = book.excel.read(False)[0]
    assert t.totals == (5,) and t.records == (HEAD, *DATA)
    book.change("column", name="Mean", formula="AVERAGE({all Price})")
    assert book.writes[0][1:] == ("AC10:AC13", ["AC10", "AC11:AC13", "'Mean", "=AVERAGE(R11C28:R13C28)"])


def test_built_in_totals_and_group_refusal(book):
    book.structured, book.total_at = "Fruit", 5
    book.rows[-1][0] = book.formulas[-1][0] = "Summary"
    book.formulas[-1][1] = "=SUBTOTAL(109,Fruit[Price])"
    assert book.excel.read(False)[0].records == (HEAD, *DATA)
    book.rows.insert(2, ["Subtotal", 8])
    book.formulas.insert(2, ["Subtotal", 8])
    book.total_at = 6
    with pytest.raises(ActionError, match="groups"):
        book.change()
    assert not book.writes


def test_formula_column_never_overwrites_existing_data(book):
    book.states["column"] = [[["later"]], [["later"]]]
    with pytest.raises(ActionError, match="write over"):
        book.change("column", name="Mean", formula="AVERAGE({all Price})")
    assert not book.writes


def test_checked_again_at_the_instant_of_writing(book, monkeypatch):
    original = book.respond
    def changed(verb, op, packet):
        if verb == "apply":
            book.rows[1][1] = 17
        return original(verb, op, packet)
    monkeypatch.setattr(book, "respond", changed)
    with pytest.raises(ActionError, match="changed"):
        book.change()
    assert not book.writes and book.rows[1][1] == 17


def test_one_copy_for_all_sheets_and_rollback_on_partial_failure(book, monkeypatch):
    respond = book.respond
    styles = {"Fruit": False, "Travel": False}
    fail = True
    def tabs(verb, op, packet):
        if verb == "read":
            path, active, sheets = respond(verb, op, packet)
            return [path, active, [sheets[0], ["Travel", *sheets[0][1:]]]]
        if verb == "verify":
            return [book.rows, book.formulas]
        target = packet[2]
        if verb == "inspect":
            return [styles[target]]
        assert packet[5] == [styles[target]]
        styles[target] = packet[4]
        status = "partial" if fail and target == "Travel" and verb == "apply" else "done"
        return [status, [styles[target]]]
    monkeypatch.setattr(book, "respond", tabs)
    excel = book.excel
    with pytest.raises(ActionError, match="put the table back"):
        excel.change(excel.read(True), "bold", [(), ()], True)
    assert not any(styles.values()) and not excel.copies
    fail = False
    ticket = excel.change(excel.read(True), "bold", [(), ()], True)
    assert all(styles.values()) and list(excel.copies) == [ticket]
    excel.undo(ticket)
    assert not any(styles.values()) and not excel.copies


def test_expired_or_unauthorised_follow_up_never_writes(book, monkeypatch, tmp_path):
    b, _ = together.everything(tmp_path, monkeypatch)
    s = together.excel_in_front(b, book.excel)
    s.handle("Make the header bold", None)
    b.actions.answer_pending("send it")
    assert not book.writes
    b.actions.pending.expires = 0
    b.actions.answer_pending("yes")
    assert not book.writes
