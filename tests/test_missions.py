"""Mission mode: the board, what fills it, and what is said about it (jarvis/missions.py). The work itself is tests/test_errands.py."""
import json
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
import test_errands
from test_errands import ANSWER, Claude, Clock, ok
from test_hud import CFG, CHROME

from jarvis.actions.pc import ActionError
from jarvis.hud import EventBus, Hud
from jarvis.hud.stage import Stage
from jarvis.missions import Missions, _heard_figure, aim
from jarvis.own_chrome import OwnChrome

ROOT = Path(__file__).resolve().parent.parent
AMMAN = {"name": "Amman", "country": "Jordan", "code": "JO", "lat": 31.95, "lon": 35.93}
START = Clock().t.date()
DAY = [(START + timedelta(days=n)).isoformat() for n in range(12, 15)]
PLAN = {"title": "the Aqaba plan", "say": "Three days in Aqaba, by car.", "sends": [], "uses": [], "questions": [],
        "parts": [{"what": "Compare hotels", "check": "three with prices"}, {"what": "Find things to do", "check": "open then"}, {"what": "Put it together", "check": "a file"}],
        "mission": {"name": "Weekend in Aqaba", "trip": True, "start": DAY[0], "end": DAY[2], "limit": 200, "currency": "jod", "places": [{"name": "Aqaba", "town": "Jordan"}, {"name": "Petra", "town": "Jordan"}],
                    "timeline": [{"day": DAY[0], "at": "", "what": "Drive down", "place": ""}], "costs": ["Hotel", "Petrol"]}}


class Weather:
    units = "celsius"

    def home(self):
        return AMMAN


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import jarvis.weather

    def locate(name, near=""):
        raise OSError("no internet here")
    monkeypatch.setattr(jarvis.weather, "locate", locate)


def missions(tmp_path, *goes, plan=PLAN, clock=None, **kw):
    e = test_errands.errands(tmp_path, Claude(*goes), plan, clock)
    m = Missions(e, path=tmp_path / "missions.json", weather=Weather(), now=e.now, **kw)
    m.changed = lambda: None  # the tests say when it looks
    m.stage = Stage(EventBus())
    m.stage.window = lambda what: True
    return m


def board(m):
    m.refresh(ask=True)
    return m.stage.card["mission"]


def fill(t, prompt):
    t("progress", part=1, state="doing")
    fill.said = [t("board", places=[{"name": "Aqaba Fort", "town": "Aqaba, Jordan", "lat": 29.521, "lon": 35.002, "note": "Free to walk in"}],
                   timeline=[{"day": DAY[0], "at": "9:00", "what": "Drive down", "place": "Aqaba", "sure": True}, {"day": DAY[0], "at": "17:00", "what": "See the fort", "place": "Aqaba Fort"}],
                   costs=[{"what": "Hotel", "amount": 120, "source": "hotel.example"}, {"what": "Dinner", "amount": 30, "source": ""}])]
    fill.said.append(t("board", costs=[{"what": "petrol", "amount": 95, "source": "280 km each way"}], places=[{"name": "Atlantis", "lat": 0, "lon": 0}]))
    fill.tools = [x["name"] for x in t.ask("tools/list")["tools"]]
    for n in (1, 2, 3):
        t("progress", part=n, state="done", note="fine")
    return ANSWER


# ---------- the board ----------
def test_it_is_planned_and_worked_through_on_the_board(tmp_path):
    m = missions(tmp_path, fill, ok(1, 2, 3, say="The Tala is the best."))
    seen = []
    plan = m.errands.plan
    m.errands.plan = lambda prompt, schema: seen.append((m.stage.card["mission"]["state"], schema)) or plan(prompt, schema)
    did, said = m.act("start", "plan my Aqaba trip")
    assert did == "done" and said.startswith("Three days in Aqaba, by car. ") and said.count(".") >= 2
    assert seen[0][0] == "planning" and "mission" in seen[0][1]["required"]  # the board is up while he thinks
    test_errands.wait(m.errands)
    b = board(m)
    assert m.stage.card["title"] == "Weekend in Aqaba" and m.stage.card["private"] and list(m.stage.open) == ["card"]
    assert b["state"] == "done" and (b["done"], b["total"]) == (3, 3) and [p["name"] for p in b["marks"]] == ["Aqaba", "Aqaba Fort", "Petra"]
    assert b["budget"] == {"limit": 200, "currency": "JOD", "spent": 215, "left": -15, "lines": [
        {"what": "Hotel", "amount": 120, "source": "hotel.example"}, {"what": "Petrol", "amount": 95, "source": "280 km each way"}, {"what": "Dinner", "amount": None, "source": ""}]}
    assert [len(d["rows"]) for d in b["days"]] == [2, 0, 0] and b["days"][0]["rows"][0] == {"at": "9:00 AM", "what": "Drive down", "place": "Aqaba", "sure": True}
    assert "say where it comes from" in fill.said[0] and "over the budget" in fill.said[1] and "Atlantis" in fill.said[1]
    assert "board" in fill.tools and "The board now:" in m.errands.claude.prompts[0] and "Hotel 120 (hotel.example)" in m.errands.claude.prompts[1]
    m.errands.tell()
    assert "The Tala is the best" in m.errands.said[0] and m.errands.card is None  # the board shows it


def test_what_he_asks_first_is_on_the_board_once_it_is_answered(tmp_path):
    plan = {**PLAN, "questions": ["When are you going?", "How much may it cost?"], "mission": {**PLAN["mission"], "start": "", "end": "", "limit": 0, "currency": "", "timeline": []}}
    m = missions(tmp_path, fill, ok(1, 2, 3), plan=plan)
    m.start("plan my Aqaba trip")
    assert board(m)["state"] == "asking" and not board(m)["days"]
    first, last = (date.fromisoformat(d) for d in (DAY[0], DAY[2]))
    m.errands.runner.answer_pending(f"From {first:%B} {first.day} to {last:%B} {last.day}, with 4 of us")
    assert board(m)["when"].startswith(str(first.day)) and len(board(m)["days"]) == 3 and board(m)["budget"]["limit"] is None
    m.errands.runner.answer_pending("About 150")
    assert board(m)["budget"]["limit"] == 150 and board(m)["budget"]["currency"] == "JOD"


@pytest.mark.parametrize("no", ["cancel", "stop"])
def test_called_off_before_it_begins_it_is_gone(tmp_path, no):
    m = missions(tmp_path, plan={**PLAN, "questions": ["When?"]})
    m.start("plan my Aqaba trip")
    m.errands.runner.answer_pending(no)
    m.refresh()
    assert not m.missions and not m.stage.open and not m.stage.cards


def test_one_that_cannot_be_planned_leaves_nothing_behind(tmp_path):
    from jarvis.codex_backend import CodexError

    m = missions(tmp_path)

    def fails(prompt, schema):
        raise CodexError("limit", "limit")
    m.errands.plan = fails
    with pytest.raises(ActionError):
        m.start("plan my Aqaba trip")
    assert not m.missions and not m.stage.open


def test_a_plan_full_of_nonsense_does_no_harm(tmp_path):
    m = missions(tmp_path, lambda t, p: time.sleep(0.2) or ANSWER, plan={**PLAN, "mission": {"name": 7, "places": ["x", {"name": None}, {"name": "Nowhere at all", "town": "Jordan"}], "timeline": [{"day": "soon", "at": "25:99", "what": "Go"}, 3],
                                                                                         "start": "2020-01-01", "end": "x", "limit": "lots", "costs": [1, "Hotel"], "currency": "dinars"}})
    m.start("plan it")
    b = board(m)
    assert m.stage.card["title"] == "7" and not b["marks"] and b["days"] == [{"day": "", "name": "Not on a day yet", "rows": [{"at": "", "what": "Go", "place": "", "sure": False}], "weather": None}]
    assert b["budget"]["limit"] is None and b["look"][:2] == [35.93, 31.95]
    m.stop(m.missions[0])


def test_it_is_carried_on_after_a_restart(tmp_path):
    m = missions(tmp_path, fill, ok(1, 2, 3))
    m.start("plan my Aqaba trip")
    test_errands.wait(m.errands)
    m.refresh()
    again = Missions(m.errands, path=tmp_path / "missions.json", weather=Weather(), now=m.now)
    again.stage = Stage(EventBus())
    assert again.missions == m.missions and again.handle("show me the mission").startswith("Weekend in Aqaba is ready")


def test_where_things_are(tmp_path):
    m = missions(tmp_path)
    assert m._where("Aqaba Fort", "Aqaba, Jordan", 48.8, 2.3) is None  # not in Paris
    assert m._where("Aqaba Fort", "Aqaba, Jordan", 29.52, 35.0) == {"lat": 29.52, "lon": 35.0}
    assert round(m._where("Petra", "Jordan")["lat"]) == 30 and m._where("Blue Hole Café", "Aqaba, Jordan") is None
    near, far = aim([{"lat": 29.52, "lon": 35.0}, {"lat": 29.53, "lon": 35.01}]), aim([{"lat": 29.5, "lon": 35}, {"lat": 40.7, "lon": -74}])
    assert near[2] == 400 and far[2] < 2 and near[:2] == [35.005, 29.525]


def test_a_trip_is_kept_as_a_trip_too(tmp_path):
    from jarvis.trips import Trips

    trips = Trips(now=Clock())
    m = missions(tmp_path, fill, ok(1, 2, 3))
    m.trips = lambda: trips
    m.start("plan my Aqaba trip")
    test_errands.wait(m.errands)
    m.refresh(ask=True)
    assert [(t["place"], t["start"], t["end"]) for t in trips.trips] == [("Aqaba", DAY[0], DAY[2])] and trips._expect[0] == ""
    trips.trips = []
    m.refresh(ask=True)
    assert not trips.trips  # called off since


# ---------- what is said ----------
@pytest.mark.parametrize("said", ["Plan my Aqaba trip", "Jarvis, plan my trip to Aqaba.", "Can you plan a weekend trip to Petra for under 200 dinars?", "Help me plan our summer holiday in Italy", "Mission mode: my birthday party",
                                  "Start a mission to climb Jebel Rum", "Plan my birthday party in mission mode", "Organise a three day camping trip"])
def test_what_starts_one(tmp_path, said):
    a = missions(tmp_path).understand(said)
    assert (a.tool, a.target, a.text) == ("mission", "start", said)


@pytest.mark.parametrize("said", ["Plan my day", "Plan a route to Aqaba", "Plan my packing list for the trip", "I have a trip to Aqaba on Friday", "What's my next trip?", "Play Mission Impossible", "What was the Apollo mission?",
                                  "Make a mission statement", "Plan my essay", "How was your trip?"])
def test_what_does_not(tmp_path, said):
    m = missions(tmp_path)
    assert m.understand(said) is None and m.handle(said) is None


@pytest.fixture
def up(tmp_path):
    m = missions(tmp_path, fill, ok(1, 2, 3))
    m.start("plan my Aqaba trip")
    test_errands.wait(m.errands)
    m.refresh()
    return m


def test_the_map_and_the_days(up):
    assert up.handle("Zoom in on the fort") == "Aqaba Fort. Free to walk in." and up.stage.card["mission"]["look"][:2] == [35.002, 29.521]
    assert up.handle("Show me day one") .endswith("Drive down and see the fort.") and up.stage.card["mission"]["focus"] == DAY[0]
    assert up.handle("show me day 1") and "Nothing is on that day yet" in up.handle("What about the last day?") and up.handle("show me day nine") is None
    assert up.handle("Show me the whole way") == "The whole way." and up.stage.card["mission"]["look"][2] < 40
    assert up.handle("zoom in") == "There." and up.stage.card["order"]["do"] == "bigger"
    assert up.handle("show me Paris") is None and up.handle("nice") is None and up.handle("turn it up") is None


def test_the_money(up):
    assert up.handle("How much is left?") == "215 dinars so far, sir, which is 15 dinars over. Still to find: dinner."
    assert up.handle("Raise the budget to 1,300 dinars.") == "The budget is 1,300 dinars, sir. That leaves 1,085 dinars."
    assert up.handle("make the budget 200") == "The budget is 200 dinars, sir. What I've found is 15 dinars over that."
    up.close(up.missions[0])
    assert up.handle("how much is left?") is None and up.handle("set the budget to 100") is None
    assert up.handle("Set the mission budget to 300 dollars") == "The budget is 300 dollars, sir. That leaves 85 dollars."
    assert [_heard_figure(x) for x in ("300", "1 500", "300 50", "1 200 000")] == [300, 1500, 300.5, 1200000]


def test_closing_and_coming_back(up):
    assert up.handle("What's next on the trip?").startswith("Drive down, on ")
    assert up.handle("Close the mission").startswith("Closed.") and not up.stage.open and up.handle("zoom in") is None
    assert up.handle("Mission mode").startswith("Weekend in Aqaba is ready") and up.up()
    assert up.handle("show me the Aqaba mission") and up.handle("show me the Tokyo mission") is None
    assert "sir" in up.handle("How's the mission going?")
    assert "is gone" in up.handle("Delete the mission") and not up.stage.open and not json.loads(up.path.read_text(encoding="utf-8"))
    assert "no mission yet" in up.handle("Mission mode")


def test_a_change_while_he_works_reaches_him_and_afterwards_it_starts_again(tmp_path):
    def works(t, prompt):
        m.handle("raise the budget to 300")
        works.heard = t("progress", part=1, state="done")
        assert m.handle("add snorkelling to the mission") == "Added to the mission, sir."
        for n in (2, 3, 4):
            t("progress", part=n, state="done")
        return ANSWER

    def more(t, prompt):
        t("progress", part=1, state="done")
        return ANSWER
    m = missions(tmp_path, works, ok(1, 2, 3, 4), more, ok(1))
    m.start("plan my Aqaba trip")
    test_errands.wait(m.errands)
    assert "it is 300 JOD now" in works.heard and [j["what"] for j in board(m)["jobs"]][-1] == "snorkelling" and board(m)["budget"]["limit"] == 300
    a = m.one_more("Add a day in Wadi Rum to the mission")
    assert (a.target, a.text) == ("add", "a day in wadi rum") and m.handle("Add a day in Wadi Rum to the mission") is None
    m.errands.plan = lambda prompt, schema: more.__setattr__("plan", prompt) or json.dumps({**PLAN, "parts": [{"what": "Look at Wadi Rum", "check": "x"}], "mission": {**PLAN["mission"], "name": "Another name"}})
    m.act(a.target, a.text)
    test_errands.wait(m.errands)
    assert "Aqaba Fort" not in more.plan and "The board now:" in more.plan
    assert m.stage.card["title"] == "Weekend in Aqaba" and [j["what"] for j in board(m)["jobs"]][-2:] == ["snorkelling", "Look at Wadi Rum"] and board(m)["state"] == "done"


def test_stopped_in_the_middle_it_keeps_what_there_is(tmp_path):
    def half(t, prompt):
        t("progress", part=1, state="done")
        m.handle("stop the mission")
        return ANSWER
    m = missions(tmp_path, half)
    m.start("plan my Aqaba trip")
    end = time.monotonic() + 20
    while m.errands.jobs and time.monotonic() < end:
        m.refresh()
        time.sleep(0.01)
    assert board(m)["state"] == "stopped" and [j["state"] for j in board(m)["jobs"]] == ["done", "left", "left"]


def test_the_map_is_whole():
    """Every cell can be read as atlas.js does, and lies where it says (tools/atlas.py)."""
    kept = json.loads((ROOT / "jarvis" / "hud" / "static" / "atlas.json").read_text(encoding="utf-8"))

    def read(text):
        out, at = [], [0, 0]
        n = shift = value = 0
        for c in text:
            value |= (ord(c) - 63 & 31) << shift
            shift += 5
            if ord(c) - 63 < 32:
                at[n % 2] += ~(value >> 1) if value & 1 else value >> 1
                n, shift, value = n + 1, 0, 0
                if n % 2 == 0:
                    out.append((at[0] / 1000, at[1] / 1000))
        return out
    for key, cell in kept["cells"].items():
        x, y = (int(v) * 10 for v in key.split(","))
        assert set(cell) <= {"land", "lakes", "borders", "roads", "main", "towns"} and all(x <= a <= x + 10 and y <= b <= y + 10 for line in cell.get("land", []) for a, b in read(line)), key
    assert {"Aqaba", "Eilat", "Amman"} <= {t[0] for t in kept["cells"]["3,2"]["towns"] + kept["cells"]["3,3"]["towns"]}


# ---------- on the display ----------
def test_closed_while_something_lies_over_it_it_stays_closed(up):
    up.stage.put_up("Something else", "x")
    assert up.stage.under and not up.up()
    up.close(up.missions[0])
    up.stage.hide("card")
    assert not up.up() and not up.stage.open


def test_the_errands_never_wait_for_the_board(up):
    """They ask for these with their own lock held, while what holds the board's lock may be asking them something."""
    m, got = up.missions[0], []
    with up._lock:
        t = threading.Thread(target=lambda: got.extend((up.has(m["id"]), up.changed(), up.begun(m["id"]), up.as_text(m["id"]))), daemon=True)
        t.start()
        t.join(5)
    assert len(got) == 4 and got[2] and "The board now:" in got[3]


def test_what_is_put_over_it_goes_and_it_is_back(up):
    s = up.stage
    s.put_up("Weather", "Sunny")
    assert s.card["title"] == "Weather" and s.open["card"]["by"] == "jarvis" and not up.up()
    s.hide("card")
    assert up.up()
    for n in range(20):
        s.put_up(f"Card {n}", "x")
    s.hide("card")
    assert up.up()
    s.hide("card")
    assert not s.open
    up.show(up.missions[0])
    s.hide()
    s.put_up("Weather", "Sunny")
    s.hide("card")
    assert not s.open  # the display was cleared


def test_undo_a_deleted_one_and_a_budget(up):
    from types import SimpleNamespace

    from jarvis.deeds_kept import MissionList

    kept, brain = MissionList(), SimpleNamespace(missions=up)
    before = kept.read(brain)
    up.handle("raise the budget to 300")
    (what, how, back), = kept.told(before, kept.read(brain), datetime.now())
    kept.undo(brain, how)
    assert what == "changed the budget of Weekend in Aqaba" and up.missions[0]["limit"] == 200
    before = kept.read(brain)
    up.handle("delete the mission")
    (what, how, back), = kept.told(before, kept.read(brain), datetime.now())
    kept.undo(brain, how)
    assert what == "deleted Weekend in Aqaba" and up.handle("mission mode")


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_what_is_added_lights_up_and_the_rest_stays_where_it_is(tmp_path):
    pytest.importorskip("websocket")
    hud = Hud(CFG, port=0)
    url = hud.start(open_window=False)
    try:
        with OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox", "--enable-unsafe-swiftshader"]).page() as page:
            page.ws.settimeout(90)
            page.call("Emulation.setDeviceMetricsOverride", width=1100, height=420, deviceScaleFactor=1, mobile=False)
            page.go(f"{url}?demo=mission")
            end = time.monotonic() + 60
            while not page.eval("!!document.querySelector('.errand-board')") and time.monotonic() < end:
                time.sleep(0.1)
            assert page.eval("document.body.classList.contains('on-mission')") and not page.eval("document.querySelectorAll('.arrives').length")
            assert page.eval("""new Promise((ok) => { const side = () => document.querySelector('.errand-board .work'); side().scrollTop = 30;
                requestAnimationFrame(() => requestAnimationFrame(() => { const c = structuredClone(hud.stage.card); c.mission.jobs[2].state = 'done'; c.mission.budget.lines[3].amount = 60; demoStage({ ...hud.stage, card: c });
                ok([side().scrollTop, ...[...document.querySelectorAll('.arrives')].map((x) => x.dataset.is)].join('|')); })); })""") == "30|Find a jeep tour in Wadi Rum done|Jeep tour 60"
            assert not page.eval("(demoStage({ ...hud.stage, panels: ['card', 'weather'] }), document.body.classList.contains('on-mission'))")  # beside something else it is a panel
    finally:
        hud.stop()


# ---------- what the review found ----------
def test_what_is_read_never_changes_their_budget(tmp_path):
    m = missions(tmp_path, lambda t, p: (t("board", limit=5000), fill(t, p))[1], ok(1, 2, 3))
    m.start("plan my Aqaba trip for under 200 dinars")
    test_errands.wait(m.errands)
    assert board(m)["budget"]["limit"] == 200 and "<board>" in m.errands.claude.prompts[1]


@pytest.mark.parametrize("no", ["stop the mission", "Cancel the mission.", "forget the mission"])
def test_the_mission_is_called_off_at_its_first_question(tmp_path, no):
    m = missions(tmp_path, plan={**PLAN, "questions": ["When?"]})
    m.start("plan my Aqaba trip")
    m.errands.runner.answer_pending(no)
    m.refresh()
    assert not m.errands.jobs and not m.missions


@pytest.mark.parametrize("how", ["no plan", "at the question", "halfway"])
def test_a_follow_up_that_comes_to_nothing_leaves_the_board_as_it_was(up, how):
    from jarvis.codex_backend import CodexError

    e, names = up.errands, [j["what"] for j in up.missions[0]["jobs"]]

    def plan(prompt, schema):
        if how == "no plan":
            raise CodexError("limit", "limit")
        return json.dumps({**PLAN, "parts": [{"what": "Snorkel", "check": "x"}], "questions": ["Where?"] if how == "at the question" else []})
    e.plan = plan
    e.claude.goes.append(lambda t, p: (t("progress", part=1, state="doing"), up.handle("stop the mission"), ANSWER)[2])
    try:
        up.act("add", "snorkelling")
    except ActionError:
        assert how == "no plan"
    if how == "at the question":
        e.runner.answer_pending("never mind")
    end = time.monotonic() + 20
    while up._job(up.missions[0]) and time.monotonic() < end:
        time.sleep(0.01)
    b = board(up)
    assert [j["what"] for j in b["jobs"]] == names + (["Snorkel"] if how == "halfway" else []) and b["state"] == ("stopped" if how == "halfway" else "done")


@pytest.mark.parametrize("said", ["organize my holiday photos", "sort out my vacation pictures into folders", "work out the journey time to London", "map out the road trip on google maps", "put together the trip report for my boss",
                                  "organise the school trip permission letter", "plan the trip budget spreadsheet"])
def test_a_trip_in_passing_is_no_mission(tmp_path, said):
    assert missions(tmp_path).understand(said) is None


@pytest.mark.parametrize("said", ["stop it", "stop that", "how much is that", "how much is it", "how much do I have left on my data plan", "add milk to it"])
def test_everyday_words_are_left_alone_while_it_is_up(up, said):
    up._just = False
    assert up.handle(said) is None and up.one_more(said) is None


def test_without_a_display_there_is_none(tmp_path):
    m = missions(tmp_path)
    m.stage = None
    with pytest.raises(ActionError):
        m.start("plan my Aqaba trip")
    assert not m.missions


def test_closed_by_another_view_it_stays_closed(up):
    up.stage.only("weather")
    up.stage.put_up("Card", "x")
    up.stage.hide("card")
    assert not up.up()


def test_one_that_failed_is_not_ready(up):
    job = up.errands.find(up.missions[0]["id"])
    job["state"] = "failed"
    up.refresh()
    assert up.stage.card["mission"]["status"] == "Not finished" and up.handle("how's the mission going").startswith("I couldn't finish Weekend in Aqaba")


def test_one_deleted_before_it_began_is_back_and_stays(tmp_path):
    m = missions(tmp_path, plan={**PLAN, "questions": ["When?"]})
    m.start("plan my Aqaba trip")
    m.refresh()
    was = json.loads(json.dumps(m.missions[0]))
    m.forget(m.missions[0])
    m.put_back(was["id"], was)
    m.refresh()
    assert m.missions and m.missions[0]["state"] == "stopped"


def test_a_trip_is_only_kept_once_the_work_begins(tmp_path):
    from jarvis.trips import Trips

    trips = Trips(now=Clock())
    m = missions(tmp_path, plan={**PLAN, "questions": ["How many of you?"]})
    m.trips = lambda: trips
    m.start("plan my Aqaba trip")
    m.refresh(ask=True)
    assert not trips.trips


def test_a_mission_goes_on_in_the_cloud_and_its_board_is_filled_in_afterwards(tmp_path):
    from test_cloud import DESK, Desk, done, settle

    from jarvis.cloud import Cloud

    m = missions(tmp_path)
    desk = Desk(lambda t, p: t("board", costs=[{"what": "Hotel", "amount": 120, "source": "hotel.example"}]) and t("progress", part=4, state="done", note="it is up") and ANSWER, ok(1, 2, 3, 4))
    m.errands.claude, m.errands.cloud = desk, Cloud(m.errands, tmp_path / "cloud.json")
    m.errands.cloud.data["session"] = DESK
    m.start("plan my Aqaba trip in the cloud")
    job = m.errands.find(m.missions[0]["id"])
    assert job["state"] == "cloud" and board(m)["status"] == "In the cloud"
    assert "- Days: " + DAY[0] in desk.sent[0] and "each cost with its source" in desk.sent[0]
    m.limit(m.missions[0], 150)
    settle(m.errands)
    assert "it is 150 JOD now" in desk.sent[1]
    assert "in the cloud" in m.status(m.missions[0]) and m.errands.card is None  # the board shows it
    desk.finishes(job["cloud"]["id"], done(1, 2, 3), details="Hotel 120 JOD (hotel.example)")
    m.errands.now.t += timedelta(minutes=10)
    m.errands._due()
    settle(m.errands)
    test_errands.wait(m.errands)
    b = board(m)
    assert b["budget"]["spent"] == 120 and b["state"] == "done" and b["jobs"][3]["what"] == "Put what was found on the board"
    assert "Hotel 120 JOD" in desk.prompts[0]
    m.errands.cloud.data["always"] = True
    m.errands.start("find a cheaper hotel in the cloud", by=m.missions[0]["id"])  # what is on the board by now was found here
    assert m.errands.find(m.missions[0]["id"])["state"] != "cloud"
