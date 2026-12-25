"""The physics lab (jarvis/lab): its figures against known results and against a second way of working them out, what is said to it, and its card."""
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from jarvis.hud.stage import Stage
from jarvis.lab import BY_KEY, EXPERIMENTS, KEY, Lab, _saying, make_lab
from jarvis.lab.motion import AIR, DRAG, flight, period, swing
from jarvis.lab.result import HEIGHT, WIDTH, Impossible
from jarvis.lab.statics import MATERIALS, bend, moment, supports
from jarvis.lab.units import plain, said, shown

STATIC = Path(__file__).parent.parent / "jarvis" / "hud" / "static"
near = lambda x, rel=1e-3: pytest.approx(x, rel=rel)


def run(key, **values):
    exp = BY_KEY[key]
    v = {**exp.start(), **values}
    assert set(v) == set(exp.start())
    return exp.run(v, {}, None)


# ---------- a beam, against the tables and against finite elements ----------
P, L, E, I = 98.1, 2.0, 200e9, 0.05 * 0.01 ** 3 / 12


@pytest.mark.parametrize("held, place, k", [("resting", 0.5, 48), ("one end", 1.0, 3), ("both ends", 0.5, 192)])
def test_a_beam_sags_as_the_tables_say(held, place, k):
    assert run("beam", held=held, place=place)["sag"] == near(P * L ** 3 / (k * E * I), 1e-9)


@pytest.mark.parametrize("held, k", [("resting", 5 / 384), ("one end", 1 / 8), ("both ends", 1 / 384)])
def test_a_beam_sags_under_its_own_weight_as_the_tables_say(held, k):
    w = 40.0
    most = max(bend(L * i / 400, 0.0, L / 2, w, L, E * I, held) for i in range(401))
    assert most == near(k * w * L ** 4 / (E * I), 1e-9)


def elements(load, at, w, held, n=40):
    """The same beam as n small ones joined up (the textbook stiffness matrix): (the sag at every joint, the push at each end)."""
    h, EI = L / n, E * I
    small = EI / h ** 3 * np.array([[12, 6 * h, -12, 6 * h], [6 * h, 4 * h * h, -6 * h, 2 * h * h], [-12, -6 * h, 12, -6 * h], [6 * h, 2 * h * h, -6 * h, 4 * h * h]])
    K, F = np.zeros((2 * n + 2, 2 * n + 2)), np.zeros(2 * n + 2)
    for i in range(n):
        K[2 * i:2 * i + 4, 2 * i:2 * i + 4] += small
        F[2 * i:2 * i + 4] += w * h / 2 * np.array([1, h / 6, 1, -h / 6])
    F[2 * round(at * n)] += load
    fixed = {"resting": [0, 2 * n], "one end": [0, 1], "both ends": [0, 1, 2 * n, 2 * n + 1]}[held]
    free = [i for i in range(2 * n + 2) if i not in fixed]
    u = np.zeros(2 * n + 2)
    u[free] = np.linalg.solve(K[np.ix_(free, free)], F[free])
    push = F - K @ u
    return u[::2], push[0], push[2 * n]


@pytest.mark.parametrize("held", ["resting", "one end", "both ends"])
@pytest.mark.parametrize("at", [0.1, 0.25, 0.5, 0.8, 1.0])
@pytest.mark.parametrize("w", [0.0, 38.5])
def test_a_beam_agrees_with_finite_elements(held, at, w):
    sags, left, right = elements(P, at, w, held)
    ours = [bend(L * i / 40, P, at * L, w, L, E * I, held) for i in range(41)]
    assert np.allclose(ours, sags, atol=1e-7 * P * L ** 3 / (E * I))
    R, S, _ = supports(P, at * L, w, L, held)
    assert (R, S) == (pytest.approx(left, abs=1e-3), pytest.approx(right, abs=1e-3)) and R + S == near(P + w * L, 1e-9)


@pytest.mark.parametrize("held", ["resting", "one end", "both ends"])
def test_the_moments_are_how_much_the_beam_curves(held):
    d, a = 1e-3, 0.7
    for x in (0.2, 0.5, 1.1, 1.7):
        y = [bend(x + s * d, P, a, 30.0, L, E * I, held) for s in (-1, 0, 1)]
        assert moment(x, P, a, 30.0, L, held) == pytest.approx(-E * I * (y[0] - 2 * y[1] + y[2]) / d ** 2, abs=0.02)


def test_the_stress_and_when_it_would_not_hold():
    r = run("beam")
    assert r["stress"] == near(P * L / 4 * 0.005 / I, 1e-9) and r["used"] == near(r["stress"] / 250e6, 1e-9) and not r.warns
    assert "for good" in run("beam", load=100).warns and "snaps" in run("beam", load=50, material="wood").warns
    assert run("beam", length=4)["sag"] == near(8 * r["sag"], 1e-9) and run("beam", thickness=0.02)["sag"] == near(r["sag"] / 8, 1e-9)
    assert all(1e9 < E < 1e12 and 1e6 < s < 2e9 for E, s, *_ in MATERIALS.values())
    with pytest.raises(Impossible, match="longer"):
        run("beam", length=0.05)


def test_a_block_on_a_slope():
    r = run("slope", friction=0)
    assert r["acceleration"] == near(9.81 / 2, 1e-9) and r["speed"] == near(math.sqrt(2 * 9.81 * 2.5), 1e-9)      # as if it had dropped 2.5 m
    r = run("slope")
    lost = r["friction"] * 5
    assert 5 * r["speed"] ** 2 / 2 + lost == near(5 * 9.81 * 2.5, 1e-9) and r["speed"] == near(r["acceleration"] * r["time"], 1e-9)
    assert "stays" in run("slope", angle=11.3).said and "slides" in run("slope", angle=11.4).said                  # arctan 0.2 = 11.31 degrees


# ---------- thrown and dropped ----------
def test_a_throw_without_air():
    r = run("throw")
    assert r["range"] == near(400 / 9.81, 1e-9) and r["height"] == near(400 / 2 / 2 / 9.81, 1e-9) and r["time"] == near(2 * 20 * math.sin(math.pi / 4) / 9.81, 1e-9)
    assert run("throw", angle=30)["range"] == near(run("throw", angle=60)["range"], 1e-9)
    r = run("throw", angle=0, height=20)
    assert r["time"] == near(math.sqrt(40 / 9.81), 1e-9) and r["lands"] == near(math.sqrt(400 + 2 * 9.81 * 20), 1e-9)
    assert run("throw", angle=90)["range"] == 0


def test_a_drop_with_and_without_air():
    r = run("drop")
    assert r["time"] == near(math.sqrt(40 / 9.81), 1e-9) and r["speed"] == near(math.sqrt(2 * 9.81 * 20), 1e-9) and r["energy"] == near(0.45 * 9.81 * 20, 1e-9)
    far = run("drop", air="air", height=2000)
    terminal = math.sqrt(2 * 0.45 * 9.81 / (AIR * DRAG * math.pi * 0.11 ** 2))
    assert far["speed"] == near(terminal, 1e-6)
    # by small steps, as a check on the formula
    t = v = y = 0.0
    k = 9.81 / terminal ** 2
    while y < 20:
        half = v + (9.81 - k * v * v) * 5e-6
        y, v, t = y + half * 1e-5, v + (9.81 - k * half * half) * 1e-5, t + 1e-5
    r = run("drop", air="air")
    assert r["time"] == near(t, 1e-4) and r["speed"] == near(v, 1e-4)


def test_a_throw_with_air():
    k = 0.5 * AIR * DRAG * math.pi * 0.11 ** 2 / 0.45
    t, x, y, vx, vy = flight(20, math.radians(45), 0, 9.81, k)
    # Euler's own way with very small steps, written another way
    X, V, dt = np.array([0.0, 0.0]), 20 * np.array([math.cos(math.pi / 4), math.sin(math.pi / 4)]), 2e-5
    steps = 0
    while X[1] >= 0:
        X, V = X + V * dt, V + (np.array([0, -9.81]) - k * np.linalg.norm(V) * V) * dt
        steps += 1
    assert x[-1] == near(X[0]) and t[-1] == near(steps * dt) and y[-1] == pytest.approx(0, abs=1e-9)
    assert run("throw", air="air")["range"] < run("throw")["range"]
    assert flight(20, 0.8, 0, 9.81, 1e-12)[1][-1] == near(flight(20, 0.8, 0, 9.81)[1][-1], 1e-6)


# ---------- swinging ----------
@pytest.mark.parametrize("deg, ratio", [(1, 1.0000190), (30, 1.017409), (90, 1.180341), (120, 1.372881), (170, 2.439363)])
def test_a_pendulum_swings_as_the_elliptic_integral_says(deg, ratio):
    assert period(1, 9.81, math.radians(deg)) / (2 * math.pi / math.sqrt(9.81)) == near(ratio, 2e-6)


def test_a_pendulum_comes_back_and_keeps_its_energy():
    T = period(1.3, 9.81, 2.0)
    qs, ws = swing(1.3, 9.81, 2.0, T, 101)
    assert qs[-1] == near(2.0, 1e-6) and ws[-1] == pytest.approx(0, abs=1e-5)
    E_ = [w * w / 2 - 9.81 / 1.3 * math.cos(q) for q, w in zip(qs, ws)]
    assert max(E_) - min(E_) < 1e-6
    r = run("pendulum")
    assert r["small"] == near(2.00607) and r["speed"] == near(math.sqrt(2 * 9.81 * (1 - math.cos(math.radians(20)))), 1e-9)
    assert r["pull"] == near(9.81 + r["speed"] ** 2, 1e-9) and run("pendulum", mass=7)["period"] == r["period"]


@pytest.mark.parametrize("c", [0, 0.5, 2.0, 10.0, 25.0])
def test_a_spring_agrees_with_small_steps(c):
    r = run("spring", damping=c)
    x, v, t, dt, i = 0.1, 0.0, 0.0, 2e-5, 0
    f = lambda x, v: (-50 * x - c * v) / 0.5
    for want_t, want_x in list(zip(r.t, r.series["x"]))[::30]:
        while t < want_t - dt / 2:
            half = v + f(x, v) * dt / 2
            mid = x + v * dt / 2
            x, v, t = x + half * dt, v + f(mid, half) * dt, t + dt
        assert want_x == pytest.approx(x, abs=2e-5)
    if not c:
        assert r["period"] == near(2 * math.pi / 10, 1e-9) and r["speed"] == near(1.0, 1e-9) and r["energy"] == near(0.25, 1e-9)
        assert max(a + b for a, b in zip(r.series["kin"], r.series["pot"])) == near(0.25, 1e-9)


@pytest.mark.parametrize("m, u, M, U, e", [(2, 3, 1, 0, 1), (2, 3, 1, 0, 0), (1, 4, 5, -2, 0.6), (3, 1, 3, 0, 1)])
def test_a_collision_keeps_momentum(m, u, M, U, e):
    r = run("collision", mass=m, speed=u, mass2=M, speed2=U, bounce=e)
    a, b = r["v1"], r["v2"]
    assert m * a + M * b == near(m * u + M * U, 1e-9) and b - a == pytest.approx(e * (u - U))
    assert m * a * a / 2 + M * b * b / 2 + r["lost"] == near(m * u * u / 2 + M * U * U / 2, 1e-9)


# ---------- going round ----------
def test_orbits_that_are_known():
    r = run("orbit", height=420e3)
    assert r["period"] / 60 == near(92.8, 0.005) and r["speed"] == near(7660, 0.002)             # the space station
    assert run("orbit", height=35_786e3)["period"] == near(86164, 0.002)                         # stays over one place: a day by the stars
    assert run("orbit", height=1.496e11 - 6.957e8, around="sun")["period"] / 86400 == near(365.25, 0.001)
    assert run("orbit", height=0)["away"] == near(11_186, 0.002)
    assert run("orbit", height=384_400e3 - 6371e3)["period"] / 86400 == near(27.4, 0.005)        # the Moon, but for its own pull


@pytest.mark.parametrize("u", [7000, 7900, 9000, 10500])
def test_an_orbit_agrees_with_small_steps(u):
    from jarvis.lab.motion import WORLDS, _coast
    _, mu, R, _ = WORLDS["earth"]
    r = run("orbit", height=1500e3, speed=u)
    xs, ys, vs = _coast(R + 1500e3, u, mu, r.t[-1], len(r.t), 400)
    far = [math.hypot(x, y) for x, y in zip(xs, ys)]
    at = [h + R for h in r.series["h"]]
    assert np.allclose(at, far, rtol=1e-4) and np.allclose(r.series["v"], vs, rtol=1e-4)


# ---------- the others ----------
def test_a_string_a_circuit_and_a_gas():
    assert run("string")["frequency"] == near(math.sqrt(70 / 0.38e-3) / 1.3, 1e-9) and run("string")["frequency"] == near(329.63, 0.003)  # the high E of a guitar
    assert run("string", harmonic=3)["frequency"] == near(3 * run("string")["frequency"], 1e-9)
    r, p = run("circuit"), run("circuit", wired="parallel")
    assert r["current"] == near(0.03, 1e-9) and r["power"] == near(0.27, 1e-9)
    assert p["whole"] == near(200 / 3, 1e-9) and p["current"] == near(0.135, 1e-9)
    assert run("gas", volume=0.022414, temperature=273.15)["pressure"] == near(101325, 1e-4)
    assert run("gas")["fast"] == near(517, 1e-3)                                                 # nitrogen at 27 °C


@pytest.mark.parametrize("u, f, image, kind", [(0.3, 0.1, 0.15, "Real"), (0.2, 0.1, 0.2, "Real"), (0.05, 0.1, 0.1, "Virtual")])
def test_a_lens(u, f, image, kind):
    r = run("lens", distance=u, focal=f)
    assert r["image"] == near(image, 1e-9) and r["magnification"] == near(image / u, 1e-9) and next(x for x in r.figures if x.key == "kind").text.startswith(kind)


def test_a_lens_at_the_focus_and_one_that_spreads():
    assert "no image" in run("lens", distance=0.1).said
    r = run("lens", shape="diverging")
    assert r["image"] == near(0.075, 1e-9) and r["magnification"] == near(0.25, 1e-9) and "virtual" in r.said


def test_decay_follows_its_half_life():
    r = run("decay", atoms=2000)
    n, half = r.series["n"], 692928.0
    for t, left in list(zip(r.t, n))[::10]:
        due = 2000 * 0.5 ** (t / half)
        assert abs(left - due) <= 4 * math.sqrt(max(due, 1)) + 1                                 # chance, and no more than chance
    assert r["tenth"] == near(half * math.log2(10), 1e-9) and r["constant"] == near(math.log(2) / half, 1e-9)


# ---------- what is drawn ----------
CASES = [(e.key, {}) for e in EXPERIMENTS] + [(e.key, {c.key: k}) for e in EXPERIMENTS for c in e.choices for k in c.options] + [
    ("beam", {"held": "one end", "place": 1.0, "load": 3000}), ("beam", {"place": 0.0}), ("throw", {"angle": 90}), ("throw", {"angle": 0, "height": 300}), ("throw", {"angle": 80, "air": "air", "speed": 300}), ("pendulum", {"angle": 175}),
    ("spring", {"damping": 40}), ("collision", {"speed2": -5, "bounce": 0}), ("orbit", {"speed": 5000}), ("orbit", {"speed": 9500}), ("orbit", {"speed": 12000}), ("string", {"harmonic": 7}), ("lens", {"distance": 0.1}), ("lens", {"distance": 0.103}), ("lens", {"distance": 0.02}),
    ("gas", {"volume": 0.001}), ("slope", {"angle": 80}), ("slope", {"angle": 3}), ("decay", {"atoms": 3})]


def spots(mark, series):
    """Every place it is drawn at, at a few moments."""
    n = len(next(iter(series.values()))) if series else 1

    def value(v, i):
        return v if isinstance(v, (int, float)) else series[v][i] if isinstance(v, str) else series[v[0]][i] * v[1] + v[2]
    for i in (0, n // 3, n // 2, n - 1):
        for p in mark.get("pts", []) + [mark[k] for k in ("at", "a", "b") if k in mark]:
            yield value(p[0], i), value(p[1], i)


@pytest.mark.parametrize("key, values", CASES, ids=str)
def test_it_is_all_drawn_inside_the_picture(key, values):
    d = json.loads(json.dumps(run(key, **values).drawn(), allow_nan=False))
    assert d["marks"] and all(len(s) == len(d["t"]) for s in d["series"].values()) and len(json.dumps(d)) < 90_000
    for m in d["marks"]:
        for x, y in spots(m, d["series"]):
            assert -30 <= x <= WIDTH + 30 and -30 <= y <= HEIGHT + 30, (m, x, y)
    for g in d["graphs"]:
        for x, y in (p for line in g["lines"] for p in line["pts"]):
            assert g["x"]["lo"] <= x <= g["x"]["hi"] * 1.001 and g["y"]["lo"] * 1.001 <= y <= g["y"]["hi"] * 1.001, g["title"]


@pytest.mark.parametrize("exp", EXPERIMENTS, ids=lambda e: e.key)
def test_each_says_what_it_assumes_and_how(exp):
    r = run(exp.key)
    assert len(r.assumes) >= 2 and r.works and r.how and r.said.endswith(".") and all(k in [f.key for f in r.figures] for k in r.main) and len(r.main) >= 1
    lab = Lab()
    assert "I'm assuming " in lab.open(exp, exp.start())


# ---------- what is said ----------
def lab(stage=None):
    it = Lab(user="Mohammed")
    it.turns = 0
    it.turn = lambda: it.turns
    it.stage = stage or Stage(SimpleNamespace(publish=lambda *a, **k: None))
    it.stage.window = lambda what: True
    return it


def test_a_beam_and_then_double_the_weight():
    it = lab()
    assert "sags 19.6 millimetres" in it.handle("Show me a beam with a weight on it.") and it.stage.card["kind"] == KEY
    assert "doubles to 39.2 millimetres" in it.handle("Now double the weight")
    assert it.values["load"] == 20 and it.stage.card["figures"][0] == {"name": it.stage.card["figures"][0]["name"], "value": "39.2 mm", "was": "19.6 mm", "main": True}
    assert any(li["ink"] == "was" for g in it.stage.card["drawn"]["graphs"] for li in g["lines"])
    assert "wood now" in it.handle("make it wood") and "Back to how it was" in it.handle("undo that") and it.values["material"] == "steel"
    assert "bends only a little" in it.handle("what are you assuming?") and "Back to the start" in it.handle("start over") and it.values["load"] == 10


@pytest.mark.parametrize("first, then, key, value", [
    ("show me a 3 metre wooden beam with a 20 kilo weight in the middle", "", "length", 3), ("show me a 3 metre wooden beam with a 20 kilo weight in the middle", "", "load", 20), ("show me a 3 metre wooden beam with a 20 kilo weight in the middle", "", "material", "wood"),
    ("show me a beam", "make it twice as long", "length", 4), ("show me a beam", "a quarter of the way along", "place", 0.25), ("show me a beam", "50 centimetres from the left", "place", 0.25), ("show me a beam", "what if it was on the moon?", "gravity", 1.62), ("show me a beam", "fix both ends", "held", "both ends"),
    ("show me a beam", "add 5 kilos", "load", 15), ("show me a beam", "half the weight", "load", 5), ("show me a beam", "20 millimetres thick", "thickness", 0.02), ("show me a cantilever with 5 kilos on the end", "", "place", 1.0),
    ("throw a ball at 30 metres per second", "", "speed", 30), ("throw a ball", "at 60 degrees", "angle", 60), ("throw a ball", "straight up", "angle", 90), ("a ball thrown up at 20 m/s", "", "angle", 90), ("throw a ball up at 20 m/s", "", "angle", 90), ("throw a ball", "add air resistance", "air", "air"), ("throw a ball", "twice as fast", "speed", 40), ("throw a ball", "make it a tennis ball", "mass", 0.058),
    ("what if I dropped a ball from 100 metres on the moon?", "", "height", 100), ("drop a ball from 100 metres", "", "height", 100),
    ("show me a pendulum", "make it 3 metres long", "length", 3), ("show me a pendulum", "from 90 degrees", "angle", 90), ("show me a mass on a spring", "stiffer", "stiffness", 62), ("show me a mass on a spring", "add damping", "damping", 0.5), ("show me a mass on a spring", "double the mass and halve the stiffness", "stiffness", 25),
    ("simulate two carts colliding", "they stick together", "bounce", 0), ("simulate two carts colliding", "the second speed to minus 2 metres per second", "speed2", -2), ("show me a satellite in orbit", "go round the moon", "around", "moon"),
    ("show me a standing wave on a string", "the third harmonic", "harmonic", 3), ("show me a converging lens", "move the object to 5 centimetres", "distance", 0.05), ("show me a converging lens", "focal length 20 cm", "focal", 0.2), ("show me a circuit with two resistors", "in parallel", "wired", "parallel"),
    ("show me radioactive decay of carbon 14", "", "half", 5700 * 31557600), ("show me the half-life of cobalt 60", "", "half", 5.27 * 31557600), ("show me a damped mass on a spring", "", "damping", 0.5), ("show me an elliptical orbit", "", "speed", 1.15 * 7672.6),
    ("show me a circuit with two resistors", "the first resistor to 50 ohms", "first", 50), ("show me radioactive decay", "carbon 14", "half", 5700 * 31557600), ("show me an ideal gas", "halve the volume", "volume", 0.0249 / 2), ("show me an ideal gas", "heat it up", "temperature", 380)])
def test_what_is_understood(first, then, key, value):
    it = lab()
    assert it.handle(first) and (not then or it.handle(then)), then or first
    if key == "temperature":
        assert it.values[key] > 300
    else:
        assert it.values[key] == (value if isinstance(value, str) else near(value, 0.01))


@pytest.mark.parametrize("text", ["show me radioactive decay of plutonium", "show me a beam of light", "show me a pendulum clock", "show me the crash", "show me a bridge", "build me a circuit board", "show me pictures of a pendulum", "explain how a pendulum works", "throw a party on friday", "simulate traffic", "drop the meeting", "what's a pendulum?",
                                  "start a circuit workout", "remind me to throw a ball at 6", "turn it up", "double it", "make it longer", "what are you assuming?", "undo that", "make it wood", "play it again", "show me a spring", "open my physics notes", "what's the weight of a car"])
def test_what_is_somebody_elses(text):
    assert lab().handle(text) is None


@pytest.mark.parametrize("text", ["turn the volume up", "set the volume to 50 percent", "play some music", "send it to Omar", "make it louder", "what time is it", "what's the weather", "open spotify", "set a timer for 10 minutes", "remind me in 5 minutes", "make a note of that", "how long is the Nile", "close chrome", "yes", "no", "thanks", "stop",
                                  "are we still on for six?", "at six", "yes, at 9", "the first one", "the other one", "leave it", "the rest", "how much is left?", "what's the time?", "10 minutes", "give me a minute", "more", "where is Mars?", "Jerash is about 35 kilometres", "London is 5,500 kilometres from Dubai", "2026-12-23", "heat the oil"])
def test_what_is_somebody_elses_with_one_up(text):
    for first in ("show me a beam", "show me an ideal gas", "throw a ball", "show me radioactive decay"):
        it = lab()
        it.handle(first)
        was = dict(it.values)
        assert it.handle(text) is None and it.values == was, first


def test_a_bare_change_only_counts_right_after():
    it = lab()
    it.handle("show me a beam")
    it.turns = 1
    assert it.handle("make it longer")
    it.turns = 4
    assert it.handle("make it longer") is None and it.handle("double it") is None and it.handle("undo that") is None
    assert it.handle("double the weight")       # by its name, it is still about what is up
    it.stage.hide("card")
    it.turns = 9
    assert it.handle("double the weight") is None
    it.handle("show me a beam")
    assert it.handle("make it longer", busy=True) is None


@pytest.mark.parametrize("exp", EXPERIMENTS, ids=lambda e: e.key)
def test_every_button_on_the_card_is_understood(exp):
    def fresh():
        it = lab()
        it.open(exp, exp.start())
        it._about()
        return it
    card = fresh().stage.card
    for s in card["sizes"]:
        for way in ("bigger", "smaller"):
            assert fresh().handle(f"make the {s['name'].lower()} {way}"), (s["name"], way)
    for c in card["choices"]:
        for o in c["options"]:
            it = fresh()
            assert it.handle(c["say"][o["key"]]), c["say"][o["key"]]
    it = fresh()
    assert all(it.handle(x) for x in ("in slow motion", "pause it", "play it", "play it again", "normal speed"))
    assert it.stage.card["order"]["do"] == "normal"


def test_the_choice_buttons_do_what_they_say():
    for e in EXPERIMENTS:
        for c in e.choices:
            for k, (name, *_) in c.options.items():
                it = lab()
                it.open(e, e.start())
                it._about()
                it.handle(_saying(c.key, k, name))
                assert it.values[c.key] == k


def test_what_cannot_be():
    it = lab()
    it.handle("show me a pendulum")
    was = dict(it.values)
    assert "no gravity" in it.handle("in zero gravity") and it.values == was
    assert "from" in it.handle("make it 5000 kilometres long") and it.values == was
    it.handle("throw a ball with air resistance")
    assert "Earth" in it.handle("on mars") or it.values["air"] == "none"


def test_from_the_phone_nothing_is_put_on_his_display():
    it = lab()
    it.far = lambda: True
    assert "sags" in it.handle("show me a beam") and it.stage.card is None
    assert "doubles" in it.handle("double the weight")


def test_what_the_planner_asks_for():
    it = lab()
    assert "sags" in it.act("beam", "a 4 metre steel beam with 15 kilos in the middle") and it.values["length"] == 4 and it.values["load"] == 15
    assert "wood" in it.act("change", "use wood and halve the weight") and it.values["load"] == 7.5
    assert "isn't one" in it.act("volcano", "") and "The lab is open" in it.act("list", "")
    assert "nothing in the lab" in lab().act("change", "double it")
    assert "beam" in it.about()


def test_off_in_the_settings():
    assert make_lab(SimpleNamespace(raw={"physics_lab": {"enabled": False}})) is None and make_lab(SimpleNamespace(raw={}))


@pytest.mark.parametrize("kind, v, text, words", [("small", 0.0196, "19.6 mm", "19.6 millimetres"), ("stress", 58.86e6, "58.9 MPa", "58.9 megapascals"), ("time", 5544.9, "92.4 min", "92.4 minutes"), ("length", 1, "1 m", "1 metre"), ("speed", 7672.6, "7.67 km/s", "7.67 kilometres per second")])
def test_how_figures_are_written_and_said(kind, v, text, words):
    assert shown(kind, v) == text and said(kind, v) == words


def test_numbers_in_words():
    assert "2.5 metres" in plain("two and a half metres") and "20" in plain("twenty kilos") and re.search(r"\b0?\.5\b|half", plain("half a metre"))


# ---------- the page ----------
def test_the_demo_is_what_he_really_shows():
    demo, it = json.loads((STATIC / "demo_lab.json").read_text(encoding="utf-8")), lab()
    for key, text in (("beam", "Show me a beam with a weight on it"), ("double", "now double the weight")):
        assert demo[key]["said"] == it.handle(text)
        real = json.loads(json.dumps(it.stage.card))
        assert {k: demo[key]["card"][k] for k in ("title", "drawn", "figures", "sizes", "choices", "assumes", "works")} == {k: real[k] for k in ("title", "drawn", "figures", "sizes", "choices", "assumes", "works")}


def test_the_page_draws_every_experiment(tmp_path):
    """Every mark there is, at the start, on the way and at the end, by lab.js itself: nothing missing and no place that isn't a number."""
    node = shutil.which("node")
    if not node:
        pytest.skip("no node here")
    cards = [run(key, **values).drawn() for key, values in CASES]
    (tmp_path / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
    (tmp_path / "go.js").write_text("""
const fs = require("fs"), vm = require("vm");
const room = vm.createContext({ document: { addEventListener() {} }, Easy: { now: { text_size: 100 } }, esc: (s) => s, performance, still: { matches: false }, hud: {} });
const Lab = vm.runInContext(fs.readFileSync(process.argv[2], "utf8") + ";Lab", room);
for (const d of JSON.parse(fs.readFileSync(process.argv[3], "utf8"))) for (const u of [0, 0.37, 1]) for (const m of d.marks) {
  const s = Lab.PAINT[m.t](m, Lab.moment(d, u, 1.5));
  if (/NaN|undefined|Infinity/.test(s)) throw Error(JSON.stringify(m).slice(0, 300) + s.slice(0, 300));
}
""", encoding="utf-8")
    subprocess.run([node, str(tmp_path / "go.js"), str(STATIC / "lab.js"), str(tmp_path / "cards.json")], check=True, timeout=60)
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "lab.css" in page and page.index("lab.js") < page.index("demo.js")
