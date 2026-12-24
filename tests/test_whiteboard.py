"""The whiteboard: drawings that are worked out and checked, and go up as they are explained."""
import copy
import itertools
import json
import math

import pytest

from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud.stage import Stage
from jarvis.main import NullBus, finish, left_unsaid, respond
from jarvis.whiteboard import SCHEMA, aloud, economics, forces, graphs, make_whiteboard, process, understand, wants_drawing
from jarvis.whiteboard.scene import HEIGHT, WIDTH, CantDraw, number


def plan(kind="economics", setup=("price ceiling",), claims=("Pmax < Pe", "Qd > Qs"), steps=None, title="Price ceilings"):
    steps = steps or [("Here is a market in equilibrium.", ["D", "S", "E"]), ("The state caps the price below that.", ["ceiling"]),
                      ("People want more. Firms offer less.", ["Qd", "Qs"]), ("That gap is a shortage.", ["shortage"])]
    return json.dumps({"kind": kind, "title": title, "setup": list(setup), "claims": list(claims), "steps": [{"say": s, "show": p} for s, p in steps]})


BALL = dict(kind="graph", title="A ball", setup=["x: time t, s, 0, 4.2", "y: height h, m", "curve h = 20t - 4.9t^2", "point top = max h", "point land = root h near 4", "tangent T = h at 1"],
            claims=["land.x > top.x", "T.slope > 0"])


# ---------- economics ----------
def every_economics_setup():
    for name, (_, allowed, _) in economics.DIAGRAMS.items():
        yield [name]
        for w in allowed.get("words", ()):
            yield [name, w]
        moves = [f"{c} {way}" for c in allowed.get("curves", ()) for way in ("left", "right")]
        for m in moves:
            yield [name, m]
        for a, b in itertools.permutations(moves, 2):
            yield [name, a, b]
        if allowed.get("slopes"):
            for d, s in itertools.product(("elastic", "inelastic", ""), repeat=2):
                for extra in ([], ["demand right"], ["supply left"]) if moves else ([],):
                    yield [name, *([f"demand {d}"] if d else []), *([f"supply {s}"] if s else []), *extra]


def test_every_economics_diagram_stays_on_the_board_and_names_real_parts():
    count = 0
    for setup in every_economics_setup():
        s = economics.draw(setup).finish()
        count += 1
        for m in s.marks:
            points = m.get("pts") or [[m["x"], m["y"]]]
            assert all(math.isfinite(v) for p in points for v in p), setup
            assert all(-1 <= x <= WIDTH + 1 and -1 <= y <= HEIGHT + 1 for x, y in points), (setup, m)
        assert {n for p, needs in s.needs.items() if p in s.parts for n in needs} <= set(s.parts), setup
    assert count > 150


@pytest.mark.parametrize("setup, holds", [
    (["market", "demand right"], "P2 > P1, Q2 > Q1"), (["market", "demand left"], "P2 < P1, Q2 < Q1"),
    (["market", "supply right"], "P2 < P1, Q2 > Q1"), (["market", "supply left"], "P2 > P1, Q2 < Q1"),
    (["market", "demand right", "supply left large"], "P3 > P2, Q3 < Q1"),
    (["tax"], "Pc > P1, Pp < P1, Q2 < Q1"), (["tax", "demand inelastic"], "consumer burden > producer burden"),
    (["tax", "supply inelastic"], "consumer burden < producer burden"), (["subsidy"], "Pc < P1, Pp > P1, Q2 > Q1"),
    (["price ceiling"], "Pmax < Pe, Qd > Qs"), (["price floor"], "Pmin > Pe, Qs > Qd"),
    (["negative production externality"], "Qm > Qopt, Pm < Popt"), (["positive production externality"], "Qm < Qopt, Pm > Popt"),
    (["negative consumption externality"], "Qm > Qopt, Pm > Popt"), (["positive consumption externality"], "Qm < Qopt, Pm < Popt"),
    (["tariff"], "Pt > Pw, Q2 > Q1, Q3 < Q4, imports after < imports before"),
    (["monopoly"], "Pm > Pc, Qm < Qc, Pm > ATC, Pm > MC"), (["monopoly", "loss"], "Pm < ATC"),
    (["perfect competition"], "P = ATC, P = MC"), (["perfect competition", "profit"], "P > ATC, P = MC"), (["perfect competition", "loss"], "P < ATC, P = MC"),
    (["ad as", "ad left"], "PL2 < PL1, Y2 < Yp"), (["ad as", "sras left"], "PL2 > PL1, Y2 < Y1"), (["ad as", "ad right", "sras left"], "Y3 = Yp, PL3 > PL2"),
    (["ad as", "recessionary gap", "ad right"], "Y1 < Yp, Y2 = Yp, PL2 > PL1"), (["ad as", "lras right"], "Y2 = Yp2, PL2 < PL1, Yp2 > Yp"),
    (["ad as", "lras right", "ad right"], "Y3 = Yp2, PL3 = PL1"),
    (["keynesian", "deep recession", "ad right"], "PL2 = PL1, Y2 > Y1"), (["keynesian", "full employment", "ad right"], "PL2 > PL1, Y2 = Y1, Y1 = Yp"),
    (["money market", "ms right"], "i2 < i1, Q2 > Q1"), (["money market", "md right"], "i2 > i1"),
    (["phillips", "ad up then long run"], "inflation2 > inflation1, unemployment2 < unemployment1, unemployment3 = unemployment1, inflation3 = inflation2"),
    (["phillips", "stagflation"], "inflation2 > inflation1, unemployment2 > unemployment1"), (["lorenz", "more equal"], "Gini2 < Gini1"),
])
def test_the_economics_is_right(setup, holds):
    first = economics.draw(setup).parts[0]
    understand(plan(setup=setup, claims=holds.split(", "), steps=[("So.", [first])]))
    for claim in holds.split(", "):  # and what isn't so is refused
        wrong = claim.translate(str.maketrans("<>", "><")) if "=" not in claim else claim.replace("=", ">")
        with pytest.raises(CantDraw, match="wrong on this diagram"):
            understand(plan(setup=setup, claims=[wrong], steps=[("So.", [first])]))


def test_a_shift_arrow_runs_from_the_old_curve_to_the_new_one():
    for setup in (["market", "demand right"], ["market", "supply left large"], ["ad as", "ad left"], ["market", "demand inelastic", "supply elastic", "demand left"]):
        s = economics.draw(setup)
        letter = {"d": "D", "s": "S", "a": "AD"}[setup[-1][0]]
        old, new = (next(m["pts"] for m in s.marks if m["part"] == f"{letter}{n}" and m["t"] == "line") for n in (1, 2))
        a, b = next(m["pts"] for m in s.marks if m["part"] == f"{letter}2" and m["t"] == "arrow")
        for (x, y), ((x0, y0), (x1, y1)) in ((a, old), (b, new)):
            assert abs(x0 + (x1 - x0) * (y - y0) / (y1 - y0) - x) < 14 and min(y0, y1) <= y <= max(y0, y1)


def test_options_a_diagram_does_not_have_are_refused_by_name():
    with pytest.raises(CantDraw, match="demand right"):
        economics.draw(["market", "demand sideways"])
    with pytest.raises(CantDraw, match="price ceiling"):
        economics.draw(["price cieling"])


# ---------- graphs ----------
def test_a_graph_is_worked_out():
    s = graphs.draw(BALL["setup"])
    assert s.values["top.x"] == pytest.approx(20 / 9.8) and s.values["top.y"] == pytest.approx(400 / 19.6)
    assert s.values["land.x"] == pytest.approx(20 / 4.9) and s.values["T.slope"] == pytest.approx(10.2, abs=1e-4)
    assert s.units["T.slope"] == "m/s" and s.units["top.y"] == "m"


def test_areas_and_crossings():
    s = graphs.draw(["x: x, 0, 6.3", "y: y", "curve f = sin(x)", "curve g = cos(x)", "point P = f meets g near 0.8", "area A = f from 0 to 6", "area B = f to g from 1 to 2"])
    assert s.values["P.x"] == pytest.approx(math.pi / 4) and s.values["A.net"] == pytest.approx(1 - math.cos(6), abs=1e-4)
    assert s.values["A.size"] == pytest.approx(4 - (1 - math.cos(6)), abs=1e-3)


@pytest.mark.parametrize("line", ["curve f = __import__('os')", "curve f = x.real", "curve f = (lambda: 1)()", "curve f = 9**9**9**9", "curve f = open(x)", "curve f = [x]"])
def test_a_formula_is_only_a_formula(line):
    with pytest.raises(CantDraw):
        graphs.draw(["x: x, 0, 1", "y: y", line])


def test_a_root_that_is_not_there_is_refused():
    with pytest.raises(CantDraw, match="reach zero"):
        graphs.draw(["x: x, -2, 2", "y: y", "curve f = x^2 + 1", "point A = root f"])


# ---------- forces ----------
SLOPE = ["body: block", "surface: slope 30", "mass: 5", "force weight = auto", "force normal = auto"]


def test_forces_are_worked_out_and_have_to_balance():
    s = forces.draw([*SLOPE, "force friction = auto up the slope", "motion: at rest", "components weight"])
    assert s.values["weight"] == pytest.approx(49) and s.values["normal"] == pytest.approx(49 * math.cos(math.pi / 6))
    assert s.values["friction"] == pytest.approx(24.5) and s.values["weight along"] == pytest.approx(24.5)
    with pytest.raises(CantDraw, match="don't balance"):
        forces.draw([*SLOPE, "force friction = 10 up the slope", "motion: at rest"])
    s = forces.draw([*SLOPE, "force friction = 10 up the slope", "motion: accelerating down the slope"])
    assert s.values["acceleration"] == pytest.approx(14.5 / 5)


@pytest.mark.parametrize("lines, why", [
    ([*SLOPE, "force friction = 10 up", "motion: accelerating down the slope"], "along the surface"),
    ([*SLOPE, "force friction = 10 down the slope", "motion: accelerating down the slope", "moving: down the slope"], "against the way"),
    (["body: ball", "mass: 1", "force weight = auto", "motion: at rest"], "balance"),
    (["body: block", "surface: flat", "mass: 1", "force weight = auto", "force pull = 3 right", "motion: accelerating right"], "normal"),
])
def test_wrong_physics_is_refused(lines, why):
    with pytest.raises(CantDraw, match=why):
        forces.draw(lines)


def test_a_sketch_needs_no_sizes():
    car = ["body: car", "surface: flat", "sketch", "force weight = auto", "force normal = weight up", "motion: accelerating left", "moving: right"]
    s = forces.draw([*car, "force friction = auto left"])
    assert s.values["normal"] == pytest.approx(s.values["weight"]) and s.values["resultant"] == pytest.approx(s.values["friction"])
    s = forces.draw([*car[:-2], "motion: accelerating right", "force thrust = auto right", "force drag = auto left"])
    assert s.values["thrust"] > s.values["drag"]
    with pytest.raises(CantDraw):
        forces.draw([*car, "force drag = auto right"])


def test_nobody_makes_up_a_mass():
    car = ["body: car", "surface: flat", "force weight = auto", "force normal = auto", "motion: accelerating left", "moving: right"]
    real = dict(kind="forces", claims=[], steps=[("The brakes slow it down.", ["friction"])])
    with pytest.raises(CantDraw, match="nobody gave the figure 1000"):
        understand(plan(setup=[*car, "mass: 1000", "force friction = 5000 left"], **real), "Draw the forces on a car that's braking")
    understand(plan(setup=[*car, "sketch", "force friction = 0.5 weight left"], **real), "Draw the forces on a car that's braking")
    understand(plan(setup=[*car, "mass: 1000", "force friction = 5000 left"], **real), "Draw the forces on a 1 tonne car braking with 5 kN")
    understand(plan(setup=[*car, "mass: 1000", "force friction = 5000 left"], **real), "Draw a braking car, make up an example with numbers")


def test_a_process_goes_round_or_along():
    s = process.draw(["a: Heat", "b: Vapour", "c: Rain", "cycle", "a -> b", "b -> c: cooling", "c -> a"])
    assert s.parts == ["board", "a", "b", "c", "a->b", "b->c", "c->a"]
    with pytest.raises(CantDraw, match="circle"):
        process.draw(["a: Heat", "b: Vapour", "c: Rain", "a -> b", "b -> c", "c -> a"])


# ---------- the plan ----------
def test_parts_go_up_when_they_are_needed():
    d = understand(plan(steps=[("Caps cause gaps.", ["shortage"]), ("The end.", [])]))
    assert d.steps[0][1][0] == "axes" and set(d.steps[0][1]) >= {"ceiling", "Qd", "Qs", "shortage", "D", "S", "E"}
    d = understand(plan())
    assert "welfare loss" not in {m["part"] for m in d.scene.marks}  # nobody spoke of it
    assert d.steps[1][1] == ["ceiling"] and d.pieces[2].i == 2 and d.pieces[3].i == 2


def test_a_figure_keeps_the_noughts_before_its_point():
    assert [number(v) for v in (250.3, 100.4, 999.7, -200.2, 120.4, 40.0, 2.50, 1000.4)] == ["250", "100", "1000", "-200", "120", "40", "2.5", "1,000"]
    s = graphs.draw(["x: time t, s, 0, 10", "y: height h, m", "curve h = 25.03t", "point P = h at 10"])
    assert aloud(s.values["P.y"], "m") == "250 metres" and "P (10, 250)" in [m.get("s") for m in s.finish().marks]


def test_an_area_between_two_lengths_is_in_square_units():
    s = graphs.draw(["x: length x, cm, 0, 5", "y: width y, cm", "curve f = x^2", "area A = f from 0 to 3"])
    assert s.units["A"] == "cm²" and aloud(s.values["A"], s.units["A"]) == "9 square centimetres"


def test_figures_are_filled_in_and_said_with_their_unit():
    d = understand(plan(**BALL, steps=[("At 20 metres per second it reaches {top.y} metres after {top.x}.", ["h", "top"]), ("Its speed at 1 second is {T.slope}.", ["T"]), ("Down.", ["land"])]),
                   "a ball thrown up at 20 m/s")
    assert d.steps[0][0] == "At 20 metres per second it reaches 20.4 metres after 2.04 seconds."
    assert d.steps[1][0].endswith("is 10.2 metres per second.")
    assert aloud(1, "s") == "1 second" and aloud(-3.5) == "minus 3.5"


@pytest.mark.parametrize("change, why", [
    (dict(claims=[]), "give the claims"), (dict(claims=["Pmax > Pe"]), "is less than Pe"), (dict(claims=["price goes up"]), "can't read the claim"),
    (dict(steps=[("Look.", ["demand curve"])]), "no part 'demand curve'"), (dict(steps=[("The price is {Pe}.", ["D"])]), "no real figures"),
    (dict(steps=[("Go on. " * 200, ["D"])]), "too long"), (dict(kind="picture"), "no kind"),
    (dict(**BALL, steps=[("It is 37.5 metres up.", ["h"])]), "37.5"), (dict(**BALL, steps=[("It is {top.z} up.", ["h"])]), "no figure"),
])
def test_a_plan_that_does_not_hold_is_refused_with_the_reason(change, why):
    with pytest.raises(CantDraw, match=why):
        understand(plan(**change), "explain it")


@pytest.mark.parametrize("raw", ["", "I'd rather not", "{}", '{"kind": "graph"}', "{not json}", '{"kind": "graph", "title": "", "setup": 3, "claims": [], "steps": []}'])
def test_anything_else_is_refused_too(raw):
    with pytest.raises(CantDraw):
        understand(raw)


# ---------- which requests ----------
@pytest.mark.parametrize("text", [
    "Draw me a supply and demand diagram", "Sketch the graph of y = x² - 4", "Can you draw the forces on a block on a slope?", "Plot y = sin(x)", "Show me how a tariff works",
    "Draw a free body diagram for a car braking", "Explain osmosis on the whiteboard", "Explain enzymes with a diagram", "Give me a diagram of the carbon cycle",
])
def test_drawings_asked_for(text):
    assert wants_drawing(text) == "draw"


@pytest.mark.parametrize("text", ["Explain how a price ceiling works", "Why do monopolies cause welfare loss?", "Teach me about negative externalities", "How does the money market work?",
                                  "What happens to price when there's an indirect tax?", "Explain projectile motion", "Walk me through the Phillips curve", "What happens to the exchange rate when interest rates rise?"])
def test_explanations_that_want_a_drawing(text):
    assert wants_drawing(text) == "explain"


@pytest.mark.parametrize("text", [
    "Draw me a cat", "Draw a picture of a dragon", "Explain this", "Explain this graph", "What's the weather?", "Open my economics notes", "What is a monopoly?", "Explain my economics IA",
    "Explain how to make pasta", "Write an essay about price ceilings", "Quiz me on elasticity", "Briefly explain price floors", "What's the derivative of x squared?", "Draw a diagram in PowerPoint",
    "What's the price of tariffs", "Play Forces by Japandroids", "Send Omar the graph", "Draw the curtains", "Explain monopoly without a diagram", "How does the car start?", "What's the exchange rate for dollars?", "How is the exchange rate today?",
])
def test_everything_else_is_left_alone(text):
    assert wants_drawing(text) == ""


# ---------- with Jarvis ----------
class Speaker:
    """Says everything at once. cut: stops as this line starts."""
    def __init__(self, cut="", silent=False):
        self.lines, self.cut, self.silent, self.last_interrupted, self.now_saying = [], cut, silent, False, ""

    def say(self, text, began=None, pace=1.0):
        self.last_interrupted = False
        for line in [text] if isinstance(text, str) else text:
            if self.silent:
                continue
            self.now_saying = str(line)
            if began:
                began(line)
            if self.cut and self.cut in line:
                self.last_interrupted, self.cut = True, ""
                return
            self.lines.append(str(line))


class Bus(NullBus):
    def __init__(self):
        self.stages = []

    def publish(self, event, **d):
        if event == "stage" and d["card"] and d["card"]["kind"] == "board" and "card" in d["panels"]:
            self.stages.append((d["card"]["key"], d["card"]["at"], d["card"].get("over", False)))


def make(*replies):
    cfg = copy.deepcopy(load_config())
    cfg.raw["cache"] = {"enabled": False}
    calls = []

    def ask(prompt, **kw):
        calls.append((prompt, kw))
        return replies[min(len(calls), len(replies)) - 1]
    brain = Brain(cfg, ask=ask, actions=None, claude=None)
    brain.show_on(Stage(Bus()))
    return brain, calls


def ask(brain, text, speaker=None):
    speaker = speaker or Speaker()
    respond(brain, speaker, text, brain.stage.bus)
    return speaker


def test_each_part_goes_up_as_he_says_it():
    brain, calls = make(plan())
    said = ask(brain, "Explain how a price ceiling works")
    assert calls[0][1]["output_schema"] == SCHEMA and "The user says: Explain how a price ceiling works" in calls[0][0]
    assert said.lines[-5:] == ["Here is a market in equilibrium.", "The state caps the price below that.", "People want more.", "Firms offer less.", "That gap is a shortage."]
    assert brain.stage.bus.stages == [("board-1", n, False) for n in range(5)] + [("board-1", 4, True)]
    assert brain.history.last().startswith("Here is a market")
    assert "That gap is a shortage." in brain.stage.card["text"]


def test_muted_he_still_draws_all_of_it():
    brain, _ = make(plan())
    ask(brain, "Explain how a price ceiling works", Speaker(silent=True))
    assert brain.stage.bus.stages[-1] == ("board-1", 4, True)


def test_a_bad_plan_is_sent_back_once():
    brain, calls = make(plan(claims=["Pmax > Pe"]), plan())
    ask(brain, "Explain how a price ceiling works")
    assert len(calls) == 2 and "It was refused" in calls[1][0] and "Pmax (3.3) is less than Pe (5)" in calls[1][0]
    assert brain.stage.card["kind"] == "board"


def test_with_no_right_drawing_he_explains_in_words():
    bad = plan(claims=["Pmax > Pe"])
    brain, calls = make(bad, bad, "I couldn't draw that one reliably, sir. A ceiling keeps the price down.")
    said = ask(brain, "Explain how a price ceiling works")
    assert len(calls) == 3 and "in words alone" in calls[2][0] and "output_schema" not in calls[2][1]
    assert "".join(said.lines).endswith("A ceiling keeps the price down.") and brain.stage.card is None


def test_none_is_only_said():
    brain, _ = make(plan(kind="none", setup=[], claims=[], steps=[("I'd rather not draw this one.", []), ("But here it is.", [])]))
    said = ask(brain, "Draw a diagram of the cell cycle")
    assert said.lines[-1].endswith("But here it is.") and brain.stage.card is None


def test_what_if_starts_from_the_drawing():
    brain, calls = make(plan(), plan(setup=["price ceiling", "supply inelastic"]))
    ask(brain, "Explain how a price ceiling works")
    ask(brain, "What if supply is inelastic?")
    assert "The drawing that is up now" in calls[1][0] and '"price ceiling"' in calls[1][0] and brain.stage.card["key"] == "board-2"


def test_what_if_after_something_else_is_not_about_the_drawing():
    brain, _ = make(plan())
    ask(brain, "Explain how a price ceiling works")
    brain.history.append(("What's on tomorrow?", "Nothing."))
    assert brain.board_question("What if it rains?") is None and brain.board_question("What if supply is inelastic?") is None


def test_draw_it_again_asks_nobody():
    brain, calls = make(plan())
    ask(brain, "Explain how a price ceiling works")
    said = ask(brain, "Draw it again")
    assert len(calls) == 1 and len(said.lines) == 5 and brain.stage.bus.stages[-6:] == [("board-2", n, False) for n in range(5)] + [("board-2", 4, True)] 
    assert ask(brain, "Say that again").lines == said.lines and len(calls) == 1


@pytest.mark.parametrize("said", ["Can you go over it again?", "Hang on, can you explain it again?", "One more time", "Start over"])
def test_other_ways_to_ask_for_it_once_more(said):
    brain, calls = make(plan())
    ask(brain, "Explain how a price ceiling works")
    assert len(ask(brain, brain.plainly(said)).lines) == 5 and len(calls) == 1


def test_start_over_is_about_the_drawing_only_right_after_it():
    brain, calls = make(plan(), "Of course, sir.")
    ask(brain, "Explain how a price ceiling works")
    brain.history.append(("play some jazz", "Jazz it is."))
    assert ask(brain, "Start over").lines != ask(brain, "Draw it again").lines


def test_wipe_and_bring_back():
    brain, calls = make(plan())
    ask(brain, "Explain how a price ceiling works")
    ask(brain, "Wipe the board, please")
    assert "card" not in brain.stage.open
    ask(brain, "Bring back the diagram")
    assert "card" in brain.stage.open and len(calls) == 1


def test_carry_on_draws_the_rest():
    brain, _ = make(plan())
    speaker = ask(brain, "Explain how a price ceiling works", Speaker(cut="People want"))
    assert brain.stage.bus.stages[-1] == ("board-1", 3, False)  # what he hadn't got to isn't up
    rest = left_unsaid(brain, speaker)
    assert rest.startswith("People want more.")
    speaker.lines.clear()
    finish(brain, speaker, brain.stage.bus, rest)
    assert speaker.lines == ["People want more.", "Firms offer less.", "That gap is a shortage."] and brain.stage.bus.stages[-1] == ("board-1", 4, True)


def test_a_failed_model_is_an_ordinary_failure():
    from jarvis.codex_backend import CodexError

    brain, _ = make(plan())
    brain.services.ask = lambda *a, **k: (_ for _ in ()).throw(CodexError("no", "limit"))
    ask(brain, "Explain how a price ceiling works")
    assert brain.failed and brain.stage.card is None


def test_off_means_off():
    cfg = copy.deepcopy(load_config())
    cfg.raw["whiteboard"] = {"enabled": False}
    assert make_whiteboard(cfg) is None and "board" not in cfg.routes
    cfg.raw.pop("whiteboard")
    make_whiteboard(cfg)
    assert cfg.routes["board"].claude_model == "opus"


# ---------- on the phone ----------
def test_the_phone_gets_the_drawing_and_then_each_step(tmp_path):
    from jarvis.phone import Phone, PhoneSpeaker
    from jarvis.voice_out import SilentSpeaker

    brain, _ = make(plan())
    bus = brain.stage.bus

    def publish(event, **d):
        phone.tap(event, d)
    bus.publish = publish
    phone = Phone(tmp_path / "phone.json", tailscale=object(), local=0)
    phone.stage, phone.speaker = brain.stage, PhoneSpeaker(SilentSpeaker())
    phone.answer = lambda text, sound: respond(brain, phone.speaker, text, bus)
    got = [json.loads(line) for line in phone.turn("Explain how a price ceiling works", None, False) if line.strip()]
    cards, steps = [x["card"] for x in got if "card" in x], [x["board"] for x in got if "board" in x]
    assert len(cards) == 1 and cards[0]["scene"]["marks"] and cards[0]["at"] == 0
    assert steps[-1] == {"key": cards[0]["key"], "at": 4, "over": True} and got[-1] == {"done": True}
    got = [json.loads(line) for line in phone.turn("Draw it again", None, False) if line.strip()]
    assert [x["card"]["key"] for x in got if "card" in x] == ["board-2"]
