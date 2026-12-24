"""Your week in 30 seconds (jarvis/week.py): only what is known, in the right seven days, shown at the right moment."""
import json
import threading
import time
import types
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from jarvis import main as jmain
from jarvis.deeds import MOST, Deed
from jarvis.gaming import LOOK_EVERY, GameMode
from jarvis.hud import Hud
from jarvis.voice_out import SilentSpeaker
from jarvis.week import Diary, Week

FRIDAY = datetime(2026, 12, 25, 18, 30)
NS = types.SimpleNamespace


class Focus:
    def __init__(self, *log):
        self.log = [{"subject": s, "start": at, "seconds": sec} for s, at, sec in log]

    def _between(self, _):
        return list(self.log)

    @staticmethod
    def _by_subject(log):
        from jarvis.focus import Focus as Real

        return Real._by_subject(log)


STUDY = Focus(("Physics", "2026-12-22T16:00", 7500), ("Economics", "2026-12-20T16:00", 4500), ("Maths", "2026-12-14T16:00", 3600), ("TOK", "2026-12-26T09:00", 999))


def week(now=FRIDAY, games=(), since="2026-12-01T00:00:00", **brain):
    parts = {"actions": None, "focus": None, "gaming": None, "ias": None, "quiz": None, "my_notes": None, "deeds": None} | brain
    diary = Diary(None, now=lambda: now)
    diary.kept.update(since=since, games=[{"game": g, "start": at, "seconds": s} for g, at, s in games])
    return Week(NS(**parts), diary, user="Mohammed", now=lambda: now)


def kinds(film):
    return [s["kind"] for s in film["scenes"]]


def scene(film, kind):
    return next(s for s in film["scenes"] if s["kind"] == kind)


# ---------- what is in it ----------
def test_the_week_is_the_seven_days_that_end_today_and_nothing_outside_them():
    w = week(focus=STUDY)
    assert w.days() == (date(2026, 12, 19), date(2026, 12, 25))
    s = scene(w.make(), "study")
    assert s["seconds"] == 12000 and [d[0] for d in s["days"]] == ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"] and s["best"] == 3
    assert s["note"] == "2 hours and 20 minutes more than the week before"
    assert s["say"] == "You studied for 3 hours and 20 minutes. Tuesday was the big one."


def test_last_week_is_the_last_one_that_ended():
    assert week().days(last=True) == (date(2026, 12, 12), date(2026, 12, 18))
    assert week(datetime(2026, 12, 26, 9)).days(last=True) == (date(2026, 12, 19), date(2026, 12, 25))


def test_everything_he_knows_gets_its_scene():
    ias = NS(kept={"plan": {"Physics": {"steps": [{"do": "Write the method", "done": "2026-12-23T17:00"}, {"do": "Old", "done": "2026-12-01T17:00"}, {"do": "To come", "done": ""}]}},
                   "done": {"Economics": "2026-12-24T10:00", "Maths": "off"}}, _name=lambda n: f"{n} IA")
    quiz = NS(record=NS(topics={"Chemistry": {"Bonding": {"when": "2026-12-21"}, "Acids": {"when": "2026-12-01"}}}))
    deeds = NS(items=[Deed(f"2026-12-2{i % 5}T10:0{i}:00", "played Not Like Us", str(i), small=True) for i in range(4)] + [Deed("2026-12-22T10:00", "added Dentist", "x", undone=True)])
    notes = NS(notes=lambda: [NS(when=datetime(2026, 12, 20, 8)), NS(when=None)])
    w = week(focus=STUDY, ias=ias, quiz=quiz, deeds=deeds, my_notes=notes, gaming=NS(), games=[("Rocket League", "2026-12-23T20:00:00", 3000), ("GTA VI", "2026-12-01T20:00:00", 9000)])
    w.diary.kept["handed"] = [{"at": "2026-12-22T12:00:00", "title": "Lab report", "subject": "Physics"}]
    film = w.make()
    assert kinds(film) == ["open", "study", "subjects", "play", "done", "jarvis", "end"]
    assert scene(film, "play")["each"] == [["Rocket League", 3000, "50 minutes"]]
    assert [r[0] for r in scene(film, "done")["each"]] == ["Economics IA", "Lab report", "Write the method", "One quiz topic", "One note"]
    assert scene(film, "jarvis")["count"] == 4 and scene(film, "jarvis")["song"] == ["Not Like Us", 4]
    assert scene(film, "end")["title"] == "Study wins" and "2 hours and 30 minutes" in scene(film, "end")["say"]
    assert "GTA" not in json.dumps(film) and "Maths IA" not in json.dumps(film) and "Dentist" not in json.dumps(film)
    assert len(film["said"].split()) < 95


def test_a_quiet_week_is_short_and_says_nothing_untrue():
    film = week(gaming=NS()).make()
    assert kinds(film) == ["open", "quiet", "end"] and "No study sessions with me and no games" in film["said"] and "thirty seconds" not in film["said"]
    assert "games" not in scene(week().make(), "quiet")["say"]  # game mode is off, so he can't know
    assert "since Tuesday" in scene(week(gaming=NS(), since="2026-12-22T10:00:00").make(), "quiet")["say"]
    assert "games" not in scene(week(gaming=NS(), since="2026-12-25T10:00:00").make(), "quiet")["say"]


def test_play_that_was_not_counted_all_week_is_said_to_be_so_and_wins_nothing():
    film = week(focus=STUDY, gaming=NS(), since="2026-12-23T10:00:00", games=[("Rocket League", "2026-12-23T20:00:00", 30000)]).make()
    assert scene(film, "play")["note"] == "Counted since Wednesday" and "win" not in scene(film, "end")["title"]


def test_a_count_that_may_be_short_is_left_out():
    many = [Deed("2026-12-24T10:00:00", "opened Chrome", str(i), small=True) for i in range(MOST)]
    assert "jarvis" not in kinds(week(deeds=NS(items=many)).make())


# ---------- the diary ----------
def diary(tmp_path, start=FRIDAY):
    clock = NS(t=1000.0)
    d = Diary(tmp_path / "week.json", now=lambda: start + timedelta(seconds=clock.t - 1000), clock=lambda: clock.t)
    return d, clock


def test_play_is_counted_while_the_game_is_on_the_screen_only(tmp_path):
    d, clock = diary(tmp_path)
    for game in ["GTA VI"] * 7 + [None] * 3 + ["GTA VI"] * 4 + ["your game"] * 5:
        d.played(game)
        clock.t += 10
    assert [(g["game"], g["seconds"]) for g in d.kept["games"]] == [("GTA VI", 90)]
    d.played("GTA VI")
    clock.t += 4000  # the PC slept
    d.played("GTA VI")
    d.save()
    assert sum(g["seconds"] for g in Diary(tmp_path / "week.json").kept["games"]) <= 100


def test_a_game_left_in_the_background_is_not_being_played():
    clock, front = NS(t=0.0), [("GTA VI", 1)]
    g = GameMode(look=lambda: front[0], alive=lambda pid: True, clock=lambda: clock.t)
    g.check()
    assert g.in_front is None  # it may only be passing
    g.check()
    assert g.in_front == "GTA VI"
    front[0] = None
    clock.t += 4 * LOOK_EVERY
    g.check()
    assert g.playing == "GTA VI" and g.in_front is None


def test_the_first_time_he_looks_back_through_the_log(tmp_path):
    rows = [("2026-12-20T20:00:00", "a", True, "GTA VI"), ("2026-12-20T21:00:00", "a", False, None), ("2026-12-21T20:00:00", "a", True, "GTA VI"),
            ("2026-12-22T08:00:00", "b", False, None), ("2026-12-22T09:00:00", "b", True, "your game"), ("2026-12-22T10:00:00", "b", False, None)]
    (tmp_path / "jarvis-2026-12-20.jsonl").write_text("broken \"game_mode\"\n" + "\n".join(
        json.dumps({"ts": at, "session": run, "event": "game_mode", "on": on, "game": game}) for at, run, on, game in rows))
    d, _ = diary(tmp_path)
    d.look_back(tmp_path)
    assert [(g["game"], g["seconds"]) for g in d.kept["games"]] == [("GTA VI", 3600)] and d.kept["since"].startswith("2026-12-20")


def test_work_is_handed_in_when_it_was_seen_to_change(tmp_path):
    d, _ = diary(tmp_path)

    def item(i, state):
        return {"id": i, "title": f"Work {i}", "course": "", "state": state}
    d.school({"upcoming": [item("1", "NOT_SUBMITTED"), item("2", "TURNED_IN_ON_TIME")], "overdue": [item("3", "NOT_SUBMITTED")]})
    assert not d.kept["handed"]  # the second was in before he first looked: he can't say when
    d.school({"upcoming": [item("1", "TURNED_IN_ON_TIME"), item("2", "TURNED_IN_ON_TIME")], "overdue": [item("3", "TURNED_IN_LATE")]})
    assert [h["title"] for h in d.kept["handed"]] == ["Work 1", "Work 3"]
    assert "late" not in json.dumps(d.kept["handed"]).lower()


def test_a_spoiled_diary_is_started_afresh(tmp_path):
    (tmp_path / "week.json").write_text("{")
    assert diary(tmp_path)[0].kept["games"] == []


# ---------- when ----------
@pytest.mark.parametrize("now, due", [
    ((25, 17, 59), False), ((25, 18, 0), True), ((25, 22, 59), True), ((25, 23, 1), False), ((26, 7, 0), False), ((26, 11, 0), True), ((27, 11, 0), False), ((24, 19, 0), False)])
def test_by_itself_on_friday_evening_or_the_day_after(now, due):
    w = week(datetime(2026, 12, *now))
    assert w.due() == (date(2026, 12, 25) if due else None)


def test_once_a_week_and_never_when_switched_off_or_shown_on_the_other_computer():
    w, told = week(), []
    w.told = told.append
    w.done(w.due())
    assert w.due() is None and told == ["week 2026-12-25"]
    w = week()
    w.turn = lambda key, due: "never"
    assert w.due() is None
    w = week()
    assert "won't" in w.handle("stop showing my week on Fridays") and w.due() is None and w.handle("show my week")


@pytest.mark.parametrize("said, day, at", [
    ("show my week every Thursday at 8", "thursday", "20:00"), ("every Sunday evening show me my week", "sunday", "18:00"), ("show me my week every Saturday at 9 in the morning", "saturday", "09:00"),
    ("move my weekly recap to every Thursday at 7:30 pm", "thursday", "19:30"), ("show my week on Fridays", "friday", "18:00")])
def test_another_day_or_time(said, day, at):
    w = week()
    assert w.handle(said) and (w.rule["day"], w.rule["at"], w.rule["on"]) == (day, at, True) and w.due() is None  # from the next one on


@pytest.mark.parametrize("said", ["show my week", "Show me my week in 30 seconds, please", "recap my week", "week in review", "how was my week?", "what did I do this week?", "play my week again", "show me last week"])
def test_asked_for(said):
    w = week(focus=STUDY)
    assert w.handle(said) and w.film["scenes"][0]["say"].startswith("Last week" if "last" in said else "Your week")


@pytest.mark.parametrize("said", ["my week", "what's my week like?", "what did you do this week?", "show me this week's calendar", "what's due this week", "plan my week", "yes", "how long did I study this week?"])
def test_not_asked_for(said):
    assert week().handle(said) is None


def test_a_yes_to_his_offer():
    w = week()
    assert w.offer().endswith("Shall I show it?") and w.answers("yes") and not w.answers("I told him yes yesterday")
    assert w.handle("yes") == w.film["said"] and not w.answers("yes")
    w.offer()
    assert "show my week" in w.handle("not now") and w.film is None
    w.offer()
    w.handle("what's the time?")
    assert not w.answers("yes")


# ---------- showing it ----------
def test_scenes_follow_his_voice():
    w, seen = week(focus=STUDY), []

    class Speaker:
        last_interrupted = False

        def say(self, lines, began):
            for line in lines:
                began(line)
                seen.append(str(line))
    film = w.make()
    w._stop.wait = lambda s: None
    assert w.show(film, Speaker(), lambda event, **d: seen.append(d.get("n", d["do"])), voiced=lambda: True)
    assert seen == [x for i, s in enumerate(film["scenes"]) for x in (i, s["say"])] + ["end"]


def test_muted_it_runs_by_the_clock_and_stop_ends_it():
    w, seen = week(), []
    film = w.make()
    for s in film["scenes"]:
        s.update(least=0.05, say="")
    import jarvis.week as jweek

    old, jweek._aloud = jweek._aloud, lambda line: -1
    try:
        assert w.show(film, SilentSpeaker(), lambda e, **d: seen.append(d.get("n", d["do"])), voiced=lambda: False) and seen == [0, 1, 2, "end"]
        film["scenes"][0]["least"] = 30
        threading.Timer(0.2, w.stop).start()
        began = time.time()
        assert not w.show(film, SilentSpeaker(), lambda *a, **d: None, voiced=lambda: False) and time.time() - began < 3
    finally:
        jweek._aloud = old


def test_the_first_page_in_sight_gets_it(tmp_path):
    from jarvis.config import load_config

    hud = Hud(load_config(Path(__file__).resolve().parent.parent / "config.yaml"), port=0)
    url = hud.start(open_window=False)
    try:
        q, got = hud.bus.subscribe(), []

        def page():
            ev = q.get(timeout=5)
            for film in ("not this one", ev["id"], ev["id"]):
                r = urllib.request.Request(url + "api/week", json.dumps({"id": film}).encode(), {"Content-Type": "application/json"})
                got.append(json.loads(urllib.request.urlopen(r, timeout=5).read())["ok"])
        t = threading.Thread(target=page)
        t.start()
        assert hud.bus.offer_week({"scenes": [1]}, wait=5)
        t.join(5)
        assert got == [False, True, False]
        assert not hud.bus.offer_week({"scenes": [1]}, wait=0.05) and not hud.bus.claim_week(None)
    finally:
        hud.stop()


def showing(taken, asked=False, **more):
    bus = jmain.NullBus()
    bus.muted, bus.watched, bus.offers, bus.said = {"voice": False}, lambda: True, [], []
    bus.offer_week = lambda film, wait: (bus.offers.append(wait), taken.pop(0))[1]
    w = week()
    w.show = lambda *a, **k: bus.said.append(speaker.scene)
    stage = NS(moved=[], cards=[], window=lambda what: stage.moved.append(what) or True, put_up=lambda **c: stage.cards.append(c))
    brain = NS(week=w, gaming=None, stage=stage)
    speaker = NS(**more)
    return jmain._show_week(brain, w.make(), speaker, bus, asked=asked), stage, bus, speaker


def test_his_window_only_comes_up_when_asked_and_only_if_it_must():
    seen, stage, bus, speaker = showing([True], asked=True)
    assert seen and not stage.moved and bus.said == [True] and not speaker.scene and stage.cards[0]["private"]
    seen, stage, *_ = showing([False, True], asked=True)
    assert seen and stage.moved == ["restore"]
    seen, stage, *_ = showing([False])
    assert not seen and not stage.moved and not stage.cards
    assert not showing([True], far=True)[0]  # from the phone it is only told


def test_nothing_in_sight_of_it_is_shown_in_a_game():
    bus = NS(offer_week=lambda *a, **k: 1 / 0, watched=lambda: True)
    assert not jmain._show_week(NS(gaming=NS(playing="GTA VI")), {}, NS(), bus)
