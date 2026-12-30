"""Jarvis on the MacLock lock screen: what he shows there, what he keeps back, and what he does with the vaults."""
import json
import time
import urllib.request
from types import SimpleNamespace as NS

import pytest

from jarvis.actions import Action, ActionRunner, Plan
from jarvis.config import load_config
from jarvis.hud import Hud
from jarvis.hud.blocks import blocks, chart, runs
from tests.test_screen import FakePC

CFG = load_config()
VAULTS = ["Arabic B", "Math AA", "Physics", "Extended Essay", "Personal"]


def locked(level="private"):
    hud = Hud(CFG, port=0)
    hud.stage.window = lambda what: False
    hud.lock.level = level
    hud.lock.arrived(VAULTS)
    return hud


def ask(hud, text):
    hud.bus.publish("heard", text=text, source="voice")
    hud.stage.begin(text)


def shown(hud):
    return json.dumps(hud.lock.scene())


@pytest.mark.parametrize("said, mode", [
    ("Move the vaults out of the way.", "aside"), ("Jarvis, push the vaults aside", "aside"), ("get my vaults out of your way", "aside"),
    ("make some room", "aside"), ("slide the vaults to the side", "aside"), ("hide the vaults", "hide"), ("get rid of the vaults", "hide"),
    ("take over the lock screen", "hide"), ("dim the vaults", "dim"), ("bring the vaults back", "front"), ("bring back my vaults", "front"),
    ("show me the vaults again", "front"),
])
def test_the_vaults_move_when_told(said, mode):
    hud = locked()
    assert hud.stage.command(said)
    assert hud.lock.scene()["vaults"]["mode"] == mode


def test_opening_and_closing_a_vault():
    hud = locked()
    assert hud.stage.command("open the maths vault") is None  # not one of theirs: left to the planner
    assert hud.stage.command("open the physics vault") == "Physics, coming up."
    first = hud.lock.scene()["vaults"]
    assert first["open"] == "Physics"
    assert hud.stage.command("show me the math vault") == "Math AA, coming up."
    assert hud.stage.command("close the vault") == "Closed."
    now = hud.lock.scene()["vaults"]
    assert now["open"] == "" and now["turn"] == first["turn"] + 2


@pytest.mark.parametrize("said", ["show me the physics notes from monday", "open spotify", "show me personal bests in running",
                                  "move the meeting out of the way", "zoom out", "dim the lights"])
def test_other_requests_are_left_alone(said):
    assert locked().lock.command(said) is None


def test_nothing_moves_when_the_pc_is_not_locked():
    hud = Hud(CFG, port=0)
    assert "isn't up" in hud.stage.command("move the vaults out of the way")
    assert hud.stage.command("make some room") is None and hud.stage.command("open the physics vault") is None
    assert hud.lock.mode == "auto" and "locked" not in hud.stage.about()


def test_the_planner_can_arrange_the_vaults():
    hud = locked()
    assert "Physics" in hud.stage.about()
    assert hud.stage.act("vaults hide") and hud.lock.mode == "hide"
    assert hud.stage.act("vaults open physics") and hud.lock.opened == "Physics"
    with pytest.raises(ValueError):
        hud.stage.act("vaults open cookery")
    hud.lock.left()
    with pytest.raises(ValueError):
        hud.stage.act("vaults hide")


def test_a_card_and_the_words_show():
    hud = locked()
    ask(hud, "cheapest way to Aqaba")
    hud.bus.publish("partial", text="The seven o'clock bus.")
    hud.stage.put_up("Amman to Aqaba", "| Way | Price |\n|---|---|\n| Bus | 10 JD |")
    s = hud.lock.scene()
    assert s["heard"] == "cheapest way to Aqaba" and s["said"] == "The seven o'clock bus."
    assert s["panels"][0]["title"] == "Amman to Aqaba" and s["panels"][0]["blocks"][0]["t"] == "table"


def test_what_was_up_before_locking_stays_off():
    hud = Hud(CFG, port=0)
    ask(hud, "the secret plan")
    hud.stage.put_up("Plan", "The secret plan.")
    hud.stage.show("log")
    time.sleep(0.02)
    hud.lock.arrived(VAULTS)
    assert hud.lock.scene()["panels"] == [] and "secret" not in shown(hud)
    hud.stage.show("card")  # asked for again
    assert "secret" in shown(hud)


def test_email_is_kept_back_until_asked_for():
    hud = locked()
    actions = ActionRunner(FakePC(), None)
    hud.stage.attach(actions)
    ask(hud, "read me what Omar sent")
    hud.stage.watch("plan", actions=[Action("email_read", "Omar"), Action("open", "Outlook")])
    hud.bus.publish("partial", text="He says the secret plan is on.")
    hud.stage._show_result(Action("email_read", "Omar"), "data", "The secret plan is on.")
    assert "secret" not in shown(hud) and "Omar" not in shown(hud) and "show it anyway" in shown(hud)
    ask(hud, "what does he mean")  # still about the email
    hud.bus.publish("partial", text="The secret plan is the party.")
    assert "secret" not in shown(hud)
    assert hud.stage.command("show it anyway") == "There you are."
    assert "secret" in shown(hud)
    ask(hud, "and what time")  # that was for the one
    assert "secret" not in shown(hud)


def test_a_drafted_email_and_grades_are_private():
    hud = locked()
    ask(hud, "write to my teacher")
    hud.stage.put_up("Hello", "Dear sir, my secret.", kind="email", to="Mr Smith")
    assert "secret" not in shown(hud) and "Smith" not in shown(hud)
    hud = locked()
    ask(hud, "what grades did I get")
    hud.bus.publish("partial", text="A six in secret studies.")
    assert "secret" not in shown(hud)


def test_the_briefing_shows_without_its_email():
    hud = locked()
    ask(hud, "good morning")
    hud.stage.put_up("Tuesday", "## Email\n- Bank: secret\n\n## Calendar\n- 9:00 Chemistry", kind="briefing")
    assert "Chemistry" in shown(hud) and "secret" not in shown(hud)


def test_the_other_two_levels():
    hud = locked("everything")
    ask(hud, "read my email")
    hud.stage.put_up("Email", "secret")
    assert "secret" in shown(hud)
    hud = locked("status")
    ask(hud, "the secret plan")
    hud.stage.put_up("Plan", "secret")
    assert "secret" not in shown(hud) and hud.lock.scene()["panels"] == []


def test_each_lock_starts_afresh_but_a_dropped_line_does_not():
    hud = locked()
    hud.stage.command("hide the vaults")
    hud.lock.left()
    hud.lock.arrived(VAULTS)
    assert hud.lock.mode == "hide"
    hud.lock.left()
    hud.lock._left -= 10
    hud.lock.arrived(VAULTS)
    assert hud.lock.mode == "auto"


def test_he_never_touches_the_keyboard_or_the_lock_while_it_is_locked():
    hud = locked()
    pc = FakePC()
    actions = ActionRunner(pc, None)
    hud.stage.attach(actions)
    for a in (Action("press_keys", "escape"), Action("type_text", "1234"), Action("close_window"), Action("use_screen", text="click"),
              Action("close_app", "MacLock"), Action("close_app", "mac lock")):
        assert "locked" in actions.run(Plan("", [a])), a
    hud.lock.left()
    assert "locked" not in actions.run(Plan("", [Action("press_keys", "escape")]))


def test_the_stream_says_who_is_looking_and_sends_changes():
    hud = Hud(CFG, port=0)
    hud.start(open_window=False)
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{hud.port}/api/lock?vaults=Math%20AA%7CPhysics", timeout=5)
        first = json.loads(r.readline())
        assert first["app"] == "jarvis" and first["panels"] == []
        assert hud.lock.up and hud.lock.vaults == ["Math AA", "Physics"]
        hud.stage.put_up("Hello", "- one\n- two")
        while not (line := json.loads(r.readline())).get("panels"):
            pass
        assert line["panels"][0]["title"] == "Hello"
        hud.bus.publish("voice_level", value=0.4)
        while "loud" not in (line := json.loads(r.readline())):
            pass
        assert line == {"loud": 0.4}
        r.close()
        for _ in range(50):  # the next thing it sends finds nobody there
            hud.bus.publish("voice_level", value=0.1)
            if not hud.lock.up:
                break
            time.sleep(0.05)
        assert not hud.lock.up
    finally:
        hud.stop()


def test_markdown_as_blocks():
    assert runs("a **b** `c` *d* [e](http://x)") == [["a ", ""], ["b", "b"], [" ", ""], ["c", "c"], [" ", ""], ["d", "i"], [" ", ""], ["e", ""]]
    assert chart(["bar $", "Rent: 1,200", "Food: -80.50"])["rows"] == [["Rent", 1200.0, "$1,200"], ["Food", -80.5, "-$80.5"]]
    got = blocks("# Hi\ntext\n- [x] done\n2. two\n---\n```\ncode\n```\n```chart\nline °C\nMon: 1\nTue: 2\n```\n```chart\nbroken\n```")
    assert [b["t"] for b in got] == ["h", "p", "li", "li", "hr", "code", "line", "code"]
    assert got[2]["on"] is True and got[3]["n"] == "2."


def test_a_goodbye_is_told_apart_from_an_update(monkeypatch, tmp_path):
    """His end plays, and his wreck stays behind the vaults, only when he was shut down."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    mark = tmp_path / "Jarvis" / "shut-down-7777"
    hud = locked()
    hud.lock.started(7777)
    hud.bus.publish("state", state="offline")
    assert hud.lock.scene()["goodbye"] is False and not mark.exists()
    hud.bus.publish("state", state="offline", goodbye=True)
    assert hud.lock.scene()["goodbye"] is True and mark.exists()
    hud = locked()
    hud.lock.started(7777)
    assert hud.lock.scene()["goodbye"] is False and not mark.exists()


# ---------- his longer jobs ----------
def job(title, detail="Looking · Step 2 of 5", state="running", kind="errand", progress=0.2):
    return {"id": title[:1], "kind": kind, "state": state, "title": title, "detail": detail, "progress": progress, "listening": False}


def busy(hud, *jobs):
    hud.stage.helpers = NS(visible=True, snapshot=lambda: list(jobs), company=lambda: [{"kind": "hands", "title": "Omar"}])  # that one is only on his own display
    hud.lock._work_at = 0
    return hud.lock.scene()


def test_his_jobs_stand_beside_him():
    scene = busy(locked(), job("economics IA"), job("Trip to Petra", "Waiting for your answer", "asking", progress=None), *(job(f"Part {i}") for i in range(6)))
    assert scene["jobs"][0] == {"id": "e", "state": "running", "title": "Economics IA", "how": "Step 2 of 5", "done": 0.2, "listening": False}
    assert scene["jobs"][1]["how"] == "Needs you" and scene["jobs"][1]["done"] == -1
    assert len(scene["jobs"]) == 6 and scene["more"] == 2 and scene["note"] == "Trip to Petra needs you"


@pytest.mark.parametrize("title, detail, kind", [("Reply to Sara", "Writing · Step 1 of 2", "errand"), ("Sort the inbox", "Reading Sara's · Step 1 of 2", "errand"),
                                                 ("Book it", "Writing an email to Sara · Step 1 of 2", "errand"), ("Look at Sara's", "Using Drive", "plugin")])
def test_a_job_about_a_message_has_no_name_there(title, detail, kind):
    hud = locked()
    assert "Sara" not in json.dumps(busy(hud, job(title, detail, kind=kind)))
    hud.lock.revealed = True
    assert "Sara" in shown(hud)
    assert "Sara" in json.dumps(busy(locked("everything"), job(title, detail, kind=kind)))


@pytest.mark.parametrize("title", ["Symptoms of diabetes", "Find a therapist near me", "Credit card debt", "Ask Sara if she can lend 200", "Telegram Omar the plan"])
def test_health_money_and_people_have_no_name_there(title):
    assert title not in json.dumps(busy(locked(), job(title, "Looking · Step 1 of 2")))


def test_an_odd_job_or_song_does_not_end_the_stream():
    def broken():
        raise KeyError("detail")
    hud = locked()
    hud.song, hud.stage.work, hud.lock._work_at = NS(shown=broken), broken, 0
    scene = hud.lock.scene()
    assert scene["jobs"] == [] and scene["song"] == ""


def test_no_jobs_for_status_only_or_when_hidden():
    scene = busy(locked("status"), job("Economics IA", state="asking"))
    assert scene["jobs"] == [] and scene["note"] == ""
    hud = locked()
    busy(hud, job("Economics IA"))
    hud.stage.helpers.visible, hud.lock._work_at = False, 0
    assert hud.lock.scene()["jobs"] == []


def test_a_jobs_own_page():
    hud = locked()
    hud.stage.put_up("Economics IA", "Working.", kind="thread", private=True, thread={
        "status": "Working", "question": {"id": "q", "q": "The bread one?"}, "files": ["plan.docx", "email to Sara.docx"], "waiting": [{"to": "Sara", "how": "Email", "about": "x"}],
        "steps": [{"what": "Read it", "state": "done", "note": ""}, {"what": "Look", "state": "stuck", "note": "no luck"}, {"what": "Email Sara", "state": "todo", "note": ""}],
        "log": [{"at": "21:14", "what": "Found eight", "yours": False}, {"at": "21:09", "what": "something local", "yours": True}]})
    panel = hud.lock.scene()["panels"][0]
    assert panel["kind"] == "steps" and panel["rows"] == [["done", "Read it", ""], ["failed", "Look", ""], ["todo", "A private step", ""]]
    text = shown(hud)
    assert "1 message waits" in text and "It has made 2 files." in text
    assert not any(kept in text for kept in ("bread", "local", "Sara", "luck", "Found eight", "plan.docx"))
    assert hud.stage.command("show it anyway") == "There you are."
    text = shown(hud)
    assert all(now in text for now in ("bread", "local", "no luck", "Found eight", "plan.docx", "Email Sara", "email to Sara.docx"))


def test_a_private_jobs_page_is_covered():
    hud = locked()
    hud.stage.put_up("Reply to Sara", "x", kind="thread", private=True, thread={"status": "Working", "question": None, "files": [], "waiting": [], "steps": [], "log": []})
    assert "Sara" not in shown(hud) and "Kept private" in shown(hud)


def test_a_projects_threads():
    hud = locked()
    threads = [{"title": f"Idea {i}", "state": s, "note": "nearly there", "asks": "Which one?" if s == "waiting" else ""} for i, s in enumerate(["waiting", "review", "failed", "working"] + ["done"] * 10)]
    hud.stage.put_up("Jarvis", "x", kind="project", private=True, project={"threads": threads, "done": 10, "of": 14})
    panel = hud.lock.scene()["panels"][0]
    assert [r[0] for r in panel["rows"][:5]] == ["waiting", "waiting", "failed", "doing", "done"] and len(panel["rows"]) == 12 and panel["side"] == "10 of 14 finished"
    assert "And 2 more." in shown(hud) and "Which one?" not in shown(hud) and "nearly" not in shown(hud)
    hud.lock.revealed = True
    assert "Which one?" in shown(hud)
    hud.lock.revealed = False
    hud.stage.put_up("Omar's birthday", "x", kind="project", private=True, project={"threads": threads, "done": 10, "of": 14})
    assert "birthday" not in shown(hud)


def test_who_has_the_voice_and_what_is_playing():
    hud = locked()
    hud.song = NS(shown=lambda: {"title": "Time", "artist": "Hans Zimmer", "playing": True})
    hud.bus.publish("character", who="friday")
    scene = hud.lock.scene()
    assert (scene["name"], scene["wake"], scene["colour"], scene["song"]) == ("Friday", "Jarvis", "friday", "Time · Hans Zimmer")
    hud.bus.publish("character", who="own", own={"name": "Nova", "look": "sun", "colour": "#36c9b4"})
    assert (hud.lock.scene()["name"], hud.lock.scene()["colour"]) == ("Nova", "#36c9b4")
    hud.bus.publish("away", to="iPad")
    assert hud.lock.scene()["note"] == "On your iPad"
