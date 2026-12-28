"""Job cards use the results of checks. A successful tool call alone isn't one."""
from types import SimpleNamespace

import pytest
from test_big_jobs import hands
from test_errands import Claude, ClaudeError, all_done, ok, quick, wait
from test_one_job import World

from jarvis import proof
from jarvis.actions import Action, Plan
from jarvis.deeds import HOW, Deeds


@pytest.mark.parametrize("answer", [ClaudeError("couldn't check"), ok(1), ok(1, 2, 2),
                                    {"parts": [{"part": 2, "ok": "true"}], "say": "Done."}])
def test_incomplete_check_is_never_a_success(tmp_path, answer):
    e = quick(tmp_path, Claude(all_done, answer))
    job = wait(e)
    assert not e.pending_results(0)  # a welcome can't swallow the card
    assert not proof.complete(job)
    said = e.account()
    assert "couldn't verify" in said and "finished" not in said and "Done." not in said
    assert e.card["private"] and len(e.card["rows"]) == 3
    assert e.card["rows"][1]["state"] == "Unchecked" and "undo" not in e.card
    assert "fine" not in e.card["rows"][1]["reason"]


def test_observation_and_file_belong_to_their_own_step(tmp_path):
    e = quick(tmp_path, Claude(all_done, ok(1, 2, 3)))
    job = wait(e)
    path = tmp_path / "Totals.csv"
    path.write_text("13,25")
    part = job["parts"][1]
    part["files"] = [str(path)]
    e.account()
    one, two, _ = e.card["rows"]
    assert one["state"] == "Checked" and "Totals" not in one["proof"]
    assert "looked" in two["proof"] and "Totals.csv" in two["proof"] and "bytes" in two["proof"]
    path.write_text("")
    assert "finished" not in e.account()
    assert "missing or empty" in e.card["rows"][1]["reason"]
    e._progress(job, dict(part=2, state="doing"))
    assert "checked" not in part and "proof" not in part


def test_a_draft_is_not_a_sent_message(tmp_path):
    e = quick(tmp_path, Claude(all_done, ok(1, 2, 3)))
    job = wait(e)
    job["tray"] = [dict(whom={"name": "Rin", "kind": "email"}, state="kept", subject="Plans", text="Ready")]
    assert not proof.complete(job) and "finished" not in e._account(job)
    card = e._as_card(job)
    assert card["rows"][2]["state"] == "Unchecked"
    assert "Waiting for your yes" in card["text"] and not e.runner.outlook.sent


def test_one_step_per_action_even_when_a_window_does_not_appear():
    r = hands()
    r.pc.broken = ("Word",)
    r.run(Plan(actions=[Action("open", "Word"), Action("open", "Steam"), Action("media", "next")]))
    rows = proof.actions(r.trace)
    assert [x["state"] for x in rows] == ["Not done", "Checked", "Unchecked"]
    assert "Steam" in rows[1]["proof"] and "window" in rows[0]["reason"]
    r.pc.missing = lambda *args: None
    r.trace = []
    r.run(Plan(actions=[Action("open", "Word"), Action("open", "Steam")]))
    assert all(x["state"] == "Unchecked" for x in proof.actions(r.trace))


def test_a_job_with_several_steps_still_gets_a_card_when_set_just_before_leaving(tmp_path):
    w = World(tmp_path)
    w.away = True
    w.jobs.act("add", "open Music", "2026-12-24T22:40")
    w.reply = {"steps": [dict(tool="open", target=name, result="done") for name in ("Music", "Notes")]}
    w.at(24, 22, 40)
    cards = []
    w.jobs.say = lambda text, card: cards.append(card)
    w.away = False
    w.at(24, 22, 41)
    assert len(cards) == 1 and len(cards[0]["rows"]) == 2


def test_night_job_keeps_checks_across_a_restart(tmp_path):
    w = World(tmp_path)
    w.set("At 1 tonight, open Spotify.")
    w.reply = {"reply": "Everything done.", "steps": [
        dict(tool="open", target="Music", result="done", checked="Window found."),
        dict(tool="type_text", text="private words", result="held"),
        dict(tool="media", target="play", result="done")]}
    w.at(25, 1, 0)
    w.start()
    cards = []
    w.jobs.say = lambda text, card: cards.append((text, card))
    w.at(25, 8, 0)
    [(said, card)] = cards
    assert "couldn't verify" in said and "Everything done" not in said
    assert [r["state"] for r in card["rows"]] == ["Checked", "Not done", "Unchecked"]
    assert "private words" not in str(card)
    assert w.jobs.handle("How did the overnight job go?") and w.jobs.card == card


def test_undo_is_bound_to_its_own_card_and_asks_first(monkeypatch):
    r = hands()
    b = SimpleNamespace(actions=r, on_schedule=False, away_speaker=None, stage=SimpleNamespace())
    r.deeds = b.deeds = Deeds(b)
    seen = []
    monkeypatch.setitem(HOW, "example", lambda b, how: seen.append(how["which"]))
    with b.deeds.job("abcd1234", "calendar_add"):
        b.deeds.did("changed the list", {"do": "example", "which": "list"})
    b.deeds.did("changed the colour", {"do": "example", "which": "colour"}, group="ffff1234")
    b.stage.card = proof.card("List", [], group="abcd1234", deeds=b.deeds)
    assert b.stage.card["undo"] == "abcd1234"
    assert "isn't up" in proof.button(b, "undo job ffff1234") and not r.awaiting()
    assert "Shall I undo" in proof.button(b, "undo job abcd1234") and not seen
    r.answer_pending("no")
    assert not seen
    proof.button(b, "undo job abcd1234")
    r.answer_pending("yes")
    assert seen == ["list"]
    assert "nothing left" in proof.button(b, "undo job abcd1234")
    assert "undo" not in proof.card("List", [], group="abcd1234", deeds=b.deeds)


def test_file_undo_only_covers_the_jobs_own_outputs(tmp_path):
    e = quick(tmp_path, Claude(all_done, ok(1, 2, 3)))
    job = wait(e)
    brain = SimpleNamespace(files=None, cfg=SimpleNamespace(codex={}, path=lambda _: tmp_path))
    e.deeds = Deeds(brain)
    source = tmp_path / "source.txt"
    result = e.folder_of(job) / "result.txt"
    source.write_text("input")
    result.write_text("output")
    job["files"] = [str(result), str(source)]
    e.close_off(job)
    assert e._as_card(job)["undo"] == job["id"]
    [d] = e.deeds.reversible(job["id"])
    assert [a for a, _ in d.how["moves"]] == [str(result)]
    result.write_text("edited afterwards")
    assert "changed since" in e.deeds.undo([d])
    assert source.read_text() == "input" and result.read_text() == "edited afterwards"


def test_legion_reports_lost_parts_and_only_observed_sources():
    job = dict(state="done", topic="Ferry", report="Two crossings.", sources=[{"url": ""}],
               pieces=[dict(name="Times", state="done", source="https://example.com/times"),
                       dict(name="Prices", state="done"), dict(name="Seats", state="failed", why="timeout")])
    card = proof.background(SimpleNamespace(NAME="legion", deeds=None), job, "", dict(title="Ferry", text="Two crossings.", web=True))
    assert card["web"] and "Two crossings" in card["text"]
    times, prices, seats = card["rows"][:3]
    assert times["proof"] == "https://example.com/times" and prices["state"] == "Unchecked"
    assert seats["reason"] == "timeout" and seats["state"] == "Not done"


def test_job_button_in_the_real_conversation(tmp_path, monkeypatch):
    from together import everything

    brain, _ = everything(tmp_path, monkeypatch)
    seen = []
    monkeypatch.setitem(HOW, "example", lambda b, how: seen.append(how["which"]))
    brain.deeds.did("wrote a list", {"do": "example", "which": "list"}, group="a0b1c2d3")
    brain.stage.put_up(**proof.card("List", [proof.row("Write a list", "Checked", proof="Three lines.")],
                                   deeds=brain.deeds, group="a0b1c2d3"))
    brain.deeds.did("changed a colour", {"do": "example", "which": "colour"}, group="1234abcd")
    text = "undo job " + brain.stage.card["undo"]
    assert not brain.command(text)
    assert "Shall I undo" in brain.instant(text).text and seen == []
    assert brain.instant("yes") and seen == ["list"]


def test_each_job_owns_a_fresh_folder_even_in_the_same_minute(tmp_path):
    e = quick(tmp_path, Claude(all_done, ok(1, 2, 3)))
    job = wait(e)
    folder = e.folder_of(job)
    second = e.folder_of(dict(title=job["title"]))
    assert second != folder and not list(second.iterdir())


def test_file_undo_excludes_links_outside_the_job(tmp_path):
    e = quick(tmp_path, Claude(all_done, ok(1, 2, 3)))
    job = wait(e)
    e.deeds = Deeds(SimpleNamespace(files=None, cfg=SimpleNamespace(codex={}, path=lambda _: tmp_path)))
    result = e.folder_of(job) / "result.txt"
    result.write_text("output")
    link = tmp_path / "shortcut"
    try:
        link.symlink_to(result)
    except OSError:
        pytest.skip("symlinks unavailable")
    job["files"] = [str(link)]
    e.close_off(job)
    assert not e.deeds.reversible(job["id"])
