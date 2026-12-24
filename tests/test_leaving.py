"""When to leave: the drive with the traffic, looked at again as the time comes, and no guess passed off as live."""
import io
import json
import urllib.error
from datetime import datetime, timedelta

import pytest
from test_headsup import Calendar, Clock, event
from together import everything, owner

from jarvis import leaving
from jarvis.actions import Action, Plan
from jarvis.conversation import shown
from jarvis.headsup import HeadsUp
from jarvis.leaving import Drive, Leaving, TrafficError, look_up_drive, read_link

NOON = datetime(2026, 12, 23, 12, 0)  # a Wednesday
HOME, PADEL = {"lat": 31.95, "lon": 35.91, "label": "Somewhere Street, Amman"}, {"lat": 31.99, "lon": 35.86, "label": "Courts, Amman"}
KEY = "pk." + "a" * 40 + "." + "b" * 20


class Roads:
    """Mapbox, without the internet."""
    def __init__(self, minutes=20, usual=20, live=True):
        self.minutes, self.usual, self.live, self.asked, self.down = minutes, usual, live, [], None

    def __call__(self, key, a, b, now, depart=None):
        self.asked.append((a, b, now, depart))
        if self.down:
            raise TrafficError(self.down)
        far = depart is not None and depart - now > timedelta(minutes=30)
        return Drive(self.minutes, self.usual, self.live and not far, now.isoformat())


class Map:
    def __init__(self, **places): self.places, self.asked = places, []
    def __call__(self, words, town=None):
        self.asked.append(words)
        return self.places.get(words.replace(" ", "_"))


def make(tmp_path, *events, at=NOON, key=True, home=True, padel=True, roads=None, **kw):
    clock, roads = Clock(at), roads or Roads()
    h = HeadsUp(Calendar(*events), now=clock)
    if key:
        (tmp_path / ".jarvis_mapbox").write_text(KEY)
    it = Leaving(folder=tmp_path, headsup=lambda: h, now=clock, drive=roads, find=kw.pop("find", Map()), **kw)
    it.places.update({**({"home": HOME} if home else {}), **({"padel": PADEL} if padel else {})})
    h.event_line()
    return it, clock, roads, h


def listen(it, clock, h=None, minutes=60 * 7):
    said = []
    for _ in range(minutes):
        line = it.line()
        if line:
            said.append((f"{clock():%H:%M}", line[0]))
        if h and h.event_line():
            said.append((f"{clock():%H:%M}", "event"))
        clock.go(minutes=1)
    return said


# ---------- speaking up ----------
def test_ten_minutes_before_and_when_it_is_time(tmp_path):
    it, clock, roads, _ = make(tmp_path)
    assert it.handle("Tell me when to leave for padel at 6") == \
        "Leave home at 5:35 PM to be at padel at 6 PM, sir. It's about 20 minutes with the usual traffic for that time. I'll keep an eye on it and tell you when to go."
    said = listen(it, clock)
    assert said == [("17:25", "Leave for padel in about 10 minutes, sir. It's 20 minutes with the traffic now."),
                    ("17:35", "Time to leave for padel, sir. It's 20 minutes with the traffic now.")]
    assert len(roads.asked) < 40


def test_a_jam_brings_it_forward(tmp_path):
    it, clock, roads, _ = make(tmp_path)
    it.handle("tell me when to leave for padel at 6")
    said = listen(it, clock, minutes=300)  # until 5 PM
    assert not said
    roads.minutes = 45
    [(at, line)] = [s for s in listen(it, clock, minutes=60) if s[1].startswith("Time")]
    assert at == "17:10" and "45 minutes with the traffic now, 25 more than usual" in line


def test_calendar_events_at_known_places_only_and_only_once(tmp_path):
    six = NOON.replace(hour=18)
    it, clock, roads, h = make(tmp_path, event("Padel with Omar", six), event("Dentist", six + timedelta(hours=1), location="Abdoun"),
                               event("School trip form", six))
    it.places["school"] = PADEL
    said = listen(it, clock, h)
    assert [s[0] for s in said] == ["17:25", "17:35", "17:50", "18:50"]
    assert "Padel with Omar" in said[1][1] and said[2][1] == said[3][1] == "event"  # the usual ones, for the other two


def test_moved_event_is_worked_out_again(tmp_path):
    e = event("Padel", NOON.replace(hour=18))
    it, clock, _, h = make(tmp_path, e)
    listen(it, clock, h, minutes=60)
    e.update(start=NOON.replace(hour=16), end=NOON.replace(hour=17))
    h.outlook.all[0] = e
    assert [s[0] for s in listen(it, clock, h)] == ["15:25", "15:35"]


def test_no_connection_says_how_old_it_is(tmp_path):
    it, clock, roads, _ = make(tmp_path, at=NOON.replace(hour=17))
    it.handle("tell me when to leave for padel at 6")
    roads.down = "I can't reach Mapbox for the traffic just now."
    said = listen(it, clock, minutes=60)
    assert said[-1] == ("17:35", "Time to leave for padel, sir. It's 20 minutes when I last managed to look, at 5 PM.")


def test_never_found_out_is_owned_up_to(tmp_path):
    it, clock, roads, _ = make(tmp_path)
    roads.down = "I can't reach Mapbox for the traffic just now."
    assert it.handle("tell me when to leave for padel at 6").startswith("I can't reach Mapbox")
    [(at, line)] = listen(it, clock)
    assert at == "17:15" and "can't say when to leave for padel" in line


def test_not_live_is_never_called_live(tmp_path):
    it, *_ = make(tmp_path, roads=Roads(live=False))
    assert it.handle("how's the traffic to padel?") == "From home to padel is about 20 minutes, though I have no live traffic for those roads, sir."


def test_kept_after_a_restart_and_said_once(tmp_path):
    it, clock, roads, h = make(tmp_path)
    it.handle("tell me when to leave for padel at 6")
    clock.go(hours=5, minutes=30)
    again = Leaving(folder=tmp_path, headsup=lambda: h, now=clock, drive=roads)
    assert "in about 5 minutes" in again.line()[0]
    clock.go(minutes=6)
    assert "Time to leave" in again.line()[0]
    assert Leaving(folder=tmp_path, headsup=lambda: h, now=clock, drive=roads).line() is None


def test_a_broken_file_is_put_aside(tmp_path):
    it, *_ = make(tmp_path)
    it.handle("tell me when to leave for padel at 6")
    kept = it.file.read_text(encoding="utf-8")[:-5]
    it.file.write_text(kept, encoding="utf-8")
    Leaving(folder=tmp_path, now=lambda: NOON)._save()
    assert it.file.with_suffix(".unreadable").read_text(encoding="utf-8") == kept


def test_event_said_on_the_other_computer(tmp_path):
    it, clock, _, h = make(tmp_path, event("Padel", NOON.replace(hour=18)))
    h.turn = lambda key, due: "wait"
    assert listen(it, clock) == []


def test_daily_limit(tmp_path):
    it, *_ = make(tmp_path)
    it.used = [f"{NOON:%Y-%m-%d}", leaving.MOST_A_DAY]
    assert "as often as I may" in it.handle("how's the traffic to padel")


# ---------- talking ----------
def test_leaving_now_and_stopping(tmp_path):
    it, clock, *_ = make(tmp_path, at=NOON.replace(hour=17, minute=20))
    it.handle("tell me when to leave for padel at 6")
    assert it.handle("I'm leaving now") == "Safe journey, sir. You should be there at 5:40 PM."
    assert it.line() is None and it.handle("I'm leaving now") is None
    it.handle("tell me when to leave for padel at 7")
    assert "won't tell you" in it.handle("stop telling me when to leave for padel")
    assert not it.plans


def test_too_late_already(tmp_path):
    it, *_ = make(tmp_path, at=NOON.replace(hour=17, minute=50))
    assert it.handle("when should I leave for padel to be there by 6?") == "Now, sir. It's 20 minutes with the traffic now, so you'd be about 10 minutes late."


def test_school_at_8_is_the_morning(tmp_path):
    it, *_ = make(tmp_path)
    it.places["school"] = PADEL
    said = it.handle("when should I leave for school to be there by 8?")
    assert said.startswith("Leave home at 7:35 AM tomorrow to be at school at 8 AM tomorrow")


def test_asks_the_time_and_takes_the_answer(tmp_path):
    it, *_ = make(tmp_path)
    assert it.handle("when should I leave for padel?").startswith("What time")
    assert it.handle("six").startswith("Leave home at 5:35 PM")
    it.handle("when should I leave for padel?")
    assert it.handle("play some Drake") is None and it.handle("six") is None


def test_time_from_the_calendar(tmp_path):
    it, *_ = make(tmp_path, event("Padel with Omar", NOON.replace(hour=16)))
    assert "3:35 PM" in it.handle("when should I leave for padel?") and "3:35 PM" in it.handle("when do I need to leave?")
    assert not it.plans  # the calendar has it already


def test_first_time_it_asks_where_everything_is(tmp_path):
    find = Map(rainbow_street=HOME, taj_mall=PADEL)
    it, *_ = make(tmp_path, home=False, padel=False, find=find)
    assert it.handle("tell me when to leave for the taj mall at 6").startswith("Where is home")
    asked = it.handle("It's on Rainbow Street")
    assert "Somewhere Street" in shown(asked) and asked.endswith("Is that right?") and it.heard == "(told you where home is)"
    then = it.handle("yes")
    assert "I know where home is now" in then and "Courts" in shown(then)
    assert "Leave home at 5:35 PM to be at taj mall" in it.handle("yeah")
    assert find.asked == ["rainbow street", "taj mall"]


def test_wrong_place_then_a_copied_link(tmp_path):
    board = {"text": "hello"}
    it, *_ = make(tmp_path, home=False, find=Map(rainbow_street=PADEL), copied=lambda: board["text"])
    it.handle("I live near Rainbow Street")
    assert "another way" in it.handle("no") and "home" not in it.places
    assert "no Google Maps link" in it.handle("I've copied it")
    board["text"] = "https://www.google.com/maps/place/X/@31.9,35.8,17z/data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d31.9512!4d35.9123"
    assert "I know where padel is now" in it.handle("save the link I copied as padel")
    assert it.places["padel"]["lat"] == 31.9512


def test_the_key(tmp_path):
    board, opened = {"text": "nothing"}, []
    town = type("W", (), {"home": lambda self: {"name": "Amman", "code": "JO", "lat": 31.95, "lon": 35.93}})()
    it, _, roads, _ = make(tmp_path, key=False, home=False, copied=lambda: board["text"], opener=opened.append, weather=town)
    assert "set up traffic" in it.handle("how's the traffic to padel")
    assert "without a credit card" in it.handle("set up traffic") and opened == [leaving.SIGN_UP]
    assert "no Mapbox token" in it.handle("I've copied it")
    board["text"] = KEY
    said = it.handle("I've copied it")
    assert said == "The key works, and I can see live traffic in Amman, sir. Now tell me where home is." and it.key == KEY
    assert KEY not in (tmp_path / ".jarvis_leaving.json").read_text()
    assert HOME not in roads.asked[-1][:2]
    it.handle("set up traffic")
    roads.down = "Mapbox doesn't accept the key I have."
    board["text"] = KEY.replace("a", "c")
    assert "didn't accept" in it.handle("I've copied it") and it.key == KEY


@pytest.mark.parametrize("said", [
    "how long does it take to get to the moon", "how long does it take to get to level 5", "when should I go to bed", "I have to be in class at 8",
    "remind me to leave for padel at 5", "the gym is at 6", "my house is on fire", "I've copied it", "yes", "six", "my essay is the one I copied", "I'm on my way",
    "when should I leave my job", "tell me when Omar leaves", "what time does school start"])
def test_left_alone(tmp_path, said):
    assert make(tmp_path)[0].handle(said) is None


# ---------- the services ----------
def answered(monkeypatch, given):
    asked = []
    def get(url, params, timeout=8):
        asked.append((url, params))
        if isinstance(given, Exception):
            raise given
        return given
    monkeypatch.setattr(leaving, "_get_json", get)
    return asked


def route(levels, **kw):
    return {"routes": [{"duration": 1500, "legs": [{"annotation": {"congestion_numeric": levels}}], **kw}]}


@pytest.mark.parametrize("levels,later,live", [([10, 40, None], 0, True), ([None, None, None, 5], 0, False), ([], 0, False), ([10, 40], 180, False)])
def test_live_only_with_traffic_on_the_road_now(monkeypatch, levels, later, live):
    asked = answered(monkeypatch, route(levels, duration_typical=1020))
    d = look_up_drive(KEY, HOME, PADEL, NOON, NOON + timedelta(minutes=later))
    assert (d.minutes, d.usual, d.live) == (25, 17, live)
    url, params = asked[0]
    assert url.endswith("driving-traffic/35.91000,31.95000;35.86000,31.99000") and params.get("depart_at") == ("2026-12-23T15:00" if later else None)


@pytest.mark.parametrize("given", [urllib.error.HTTPError(f"https://x?access_token={KEY}", 401, "no", {}, io.BytesIO()), OSError(f"{KEY}"), {"code": "NoRoute", "routes": []}])
def test_trouble_never_shows_the_key(monkeypatch, given):
    answered(monkeypatch, given)
    with pytest.raises(TrafficError) as e:
        look_up_drive(KEY, HOME, PADEL, NOON)
    assert KEY not in str(e.value) and e.value.__suppress_context__ or "find a way" in str(e.value)


def test_place_search_prefers_the_users_town(monkeypatch):
    asked = answered(monkeypatch, [{"lat": "31.9", "lon": "35.8", "display_name": "Taj Mall, Saad Street, Abdoun, Amman, 11183, Jordan"}])
    assert leaving.find_place("taj mall", {"lat": 31.95, "lon": 35.93, "code": "JO"}) == {"lat": 31.9, "lon": 35.8, "label": "Taj Mall, Saad Street, Abdoun"}
    assert asked[0][1]["countrycodes"] == "jo" and asked[0][1]["viewbox"] == "35.43,32.45,36.43,31.45"


@pytest.mark.parametrize("text,point", [
    ("31.9512, 35.9123", (31.9512, 35.9123)), ("https://maps.google.com/?q=31.9512,35.9123", (31.9512, 35.9123)),
    ("https://www.google.com/maps/search/31.9512,+35.9123?entry=tts", (31.9512, 35.9123)), ("see https://www.google.com/maps/@31.9512,35.9123,15z ok", (31.9512, 35.9123)),
    ("https://evil.example/maps?q=31.9512,35.9123", None), ("hello", None), ("https://www.google.com/maps/place/Taj+Mall", None)])
def test_links(text, point):
    got = read_link(text)
    assert (got and (got["lat"], got["lon"])) == point


def test_short_link_is_followed_only_to_google(monkeypatch):
    monkeypatch.setattr(leaving, "_follow", lambda url: "https://www.google.com/maps/place/X/@31.9512,35.9123,17z")
    assert read_link("https://maps.app.goo.gl/abc")["lat"] == 31.9512


# ---------- in Jarvis ----------
def ready(tmp_path, monkeypatch):
    brain, _ = everything(tmp_path, monkeypatch)
    it = brain.leaving
    it._drive, it._find, it.now = Roads(), Map(rainbow_street=HOME), Clock(NOON)
    it.key_file.write_text(KEY)
    it.places.update(home=HOME, padel=PADEL, school=PADEL)
    return brain, it


@pytest.mark.parametrize("said,whose", [
    ("when should I leave for padel at 6", "leave"), ("tell me when to leave for school at 8", "leave"), ("how's the traffic to school", "leave"),
    ("set up traffic", "leave"), ("I live near Rainbow Street", "leave"), ("forget where padel is", "leave"), ("remind me to leave for padel at 8 tonight", "reminder"),
    ("I'm leaving for Petra on Friday", "trip"), ("when do I leave", "leave"), ("message Abbas on WhatsApp to tell me when to leave", "-> pc (a message"),
    ("when is my next lesson", "-> pc"), ("what's due this week?", "-> pc"), ("forget that I play padel", "memory")])
def test_who_takes_it(tmp_path, monkeypatch, said, whose):
    brain, _ = ready(tmp_path, monkeypatch)
    assert owner(brain, said).startswith(whose)


def test_trip_keeps_its_own_leaving(tmp_path, monkeypatch):
    brain, _ = ready(tmp_path, monkeypatch)
    owner(brain, "I'm going to Petra from Friday to Sunday")
    assert owner(brain, "when do I leave for Petra").startswith("trip")


def test_the_models_are_not_told_the_address(tmp_path, monkeypatch):
    brain, it = ready(tmp_path, monkeypatch)
    reply = brain.instant("I live near Rainbow Street")
    assert "Somewhere Street" in shown(reply.text)
    brain.instant("yes")
    kept = json.dumps(list(brain.history)).lower()
    assert "rainbow" not in kept and "somewhere street" not in kept and "told you where home is" in kept


def test_undo(tmp_path, monkeypatch):
    brain, it = ready(tmp_path, monkeypatch)
    owner(brain, "tell me when to leave for padel at 6")
    assert it.plans and "won't tell you when to leave" in owner(brain, "undo that")
    assert not it.plans


def test_the_models_action(tmp_path, monkeypatch):
    brain, it = ready(tmp_path, monkeypatch)
    said = brain.actions.run(Plan(actions=[Action("leave", "plan", to="padel", text="2026-12-23T18:00")]))
    assert "Leave home at 5:35 PM" in said
    assert "From home to padel is 20 minutes" in brain.actions.run(Plan(actions=[Action("leave", "drive", to="padel")]))
    assert "didn't catch" in brain.actions.run(Plan(actions=[Action("leave", "plan", to="padel", text="sixish")]))


def test_places_go_to_the_other_computer_but_not_the_key(tmp_path, monkeypatch):
    brain, it = ready(tmp_path, monkeypatch)
    [part] = [p for p in brain.shared.parts if p.name == "places"]
    assert part.read()["home"] == HOME and KEY not in str(part.read())
    part.write({"padel": None, "gym": PADEL})
    assert "padel" not in it.places and it.places["gym"] == PADEL


def test_off_in_the_settings(tmp_path):
    from jarvis.config import Config, load_config
    cfg = load_config()
    assert leaving.make_leaving(Config(raw={**cfg.raw, "leaving": {"enabled": False}}, routes=cfg.routes)) is None
