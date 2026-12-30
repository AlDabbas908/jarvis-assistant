"""A friend may skip every intervening release. Don't require git, an account or an intermediate conversion."""
import json
import shutil
from datetime import timedelta
from email.message import Message
from functools import partial

import pytest
import test_known
from old_copies import BUTTON, NOW, PAGE, PLACE, VERSIONS, inventory, state, write

from jarvis import carried, config, projects, release, trips, unreadable, welcome
from jarvis.downloads_log import Journal
from jarvis.cache import ResponseCache
from jarvis.alerts import Alerts
from jarvis.messages import Contacts
from jarvis.reminders import Reminders
from jarvis.repeats import Repeats
from jarvis.release import number


def value(raw, key):
    for part in key.split("."):
        raw = raw[part]
    return raw


def test_release_inventory():
    from old_copies import DATABASES, DEFAULTS, HERE, OTHER
    assert list(DEFAULTS) == list(VERSIONS)
    names, _ = state(list(VERSIONS)[-1])
    assert names == {n + ".json" for n in json.loads((HERE / "workspace.json").read_text(encoding="utf-8"))} | {
        k.split("/")[0] for k in (*DATABASES, *OTHER)} | {"recorded_voice.npz"}


@pytest.mark.parametrize("version", VERSIONS)
def test_straight_to_today(version, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setattr("jarvis.own_chrome.OwnChrome._start", test_known.no_browser)
    monkeypatch.setattr(trips, "Trips", partial(trips.Trips, now=lambda: NOW))
    monkeypatch.setattr("jarvis.walk.Walk._today", lambda self: NOW.date().isoformat())
    w, path = tmp_path / "workspace", tmp_path / "config.yaml"
    wanted = write(tmp_path, version)
    old = config.load_config(path)
    _, defaults = state(version)
    assert {k: value(old.raw, k) for k in defaults} == {k: wanted.get(k, v) for k, v in defaults.items()}

    # As on an installed copy, save edits before replacing just the distributed configuration.
    release.keep_edits(tmp_path)
    shutil.copyfile(config.ROOT / "config.yaml", path)
    assert not carried.carry(w, tmp_path)
    cfg = config.load_config(path)
    assert {k: value(cfg.raw, k) for k in wanted} == wanted
    # An untouched shipped default can evolve. A personal setting must win, including a false or zero.
    stock = config.load_config(config.ROOT / "config.yaml")
    for key in defaults.keys() - wanted.keys():
        if not key.startswith("gta."):
            assert value(cfg.raw, key) == value(stock.raw, key), key
    assert cfg.routes["pc"].sandbox == "read-only"
    assert projects.published_names(tmp_path) == ["Class"]
    assert welcome.kept(w)["answers"]["name"] == "Fera" and welcome.kept(w)["done"]
    assert not cfg.claude["enabled"] and cfg.codex["enabled"]
    assert Journal(w / ".jarvis_deeds.downloads.sqlite3", "old").read()["called"] == "Downloads"
    # Corrections invalidate the answer cache on every start. Check the old answer before that happens.
    cache = w / ".jarvis_cache.json"
    assert ResponseCache(cache)._items["what is a right angle"]["answer"] == "90 degrees"
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and p != cache}
    unreadable.check_workspace(w)
    b = test_known.build(tmp_path, cfg)
    kinds = test_known.kinds(b)
    assert [key for key, kind in kinds.items() if kind["trouble"]] == []
    _, counts = inventory(version)
    assert {k: kinds[k]["count"] for k in counts} == counts
    book = b.aloud._last()
    assert b.aloud.pace == 1.1 and book.at == 1 and book.lines[1].text == "Chapter two"
    assert b.later.marks.read("already") == "sent" and not b.later.marks.take("already")
    if number(version) >= (1, 0, 2):
        assert b.errands.post.marks.read("already") == "sent"
    if number(version) >= (1, 0, 3):
        store = b.versions.store
        copy, = store.history("draft")
        assert store.checked(copy).read_bytes() == b"Earlier draft"
    assert not b.always_allow.on
    assert b.notes.signature() == "Fera Vale" and "Nilo Vale" in b.notes.names()
    assert b.my_notes.snapshot() == {"2032-07-12 12:00:00": "Café\nline two", "2032-07-12 12:00:00#2": "梨"}
    assert b.memory.paused and not b.memory.may_learn and len(b.memory.facts) == 2
    assert [item["id"] for item in b.memory.waiting] == [7]
    assert not b.guide.tips_on and "quiz" in b.guide.used
    assert b.focus.log[0]["seconds"] == 1500
    assert b.later.items and all(i.ask for i in b.later.items)
    assert [s["tool"] for s in b.pipelines.items[0].steps] == (["open", "game"] if version == "1.0.0" else ["open"])
    person, = Contacts(tmp_path / "contacts.md", country="962").all()
    assert (person.name, person.phone, person.discord) == ("Nilo Vale", "962795551234", "nilovale")
    alerts = Alerts(None, w / ".jarvis_whatsapp.json")
    assert not alerts.anyone and [p["id"] for p in alerts.people] == ["123@lid"]
    assert not b.actions.hands_free.people
    assert [p["id"] for p in b.actions.busy.people] == (["a@lid", "b@lid"] if number(version) >= (1, 2, 2) else [])
    phone = b.phone
    headers = Message()
    headers["Host"] = "desk.example.com:7443"
    headers["Tailscale-User-Login"] = "nilo@example.com"
    assert phone.from_user(headers)
    headers["Tailscale-User-Login"] = "someone@example.com"
    assert not phone.from_user(headers)
    assert phone.knows(PAGE) and not phone.knows(PAGE, button=True)
    for shortcut, since in [("car", (1, 1, 1)), ("watch", (1, 1, 1)), ("share", (1, 4, 1))]:
        assert not phone.knows(shortcut) and not phone.knows(shortcut, place=True)
        assert phone.knows(shortcut, button=True) == (number(version) >= since)
    assert phone.knows(BUTTON, button=True) and not phone.knows(BUTTON)
    assert not phone.knows(PLACE) and not phone.knows(PLACE, button=True)
    assert phone.knows(PLACE, place=True) == (number(version) >= (1, 4, 1))
    assert not phone.knows("stranger") and not phone.alerts.words and "phone" in phone.alerts.off
    assert not [str(p.relative_to(tmp_path)) for p, raw in before.items() if not p.exists() or raw != p.read_bytes()]
    assert not list(w.glob("*.bad")) and not list(w.glob("*.unreadable"))

    # A second read after making a new note and saving state, not just an in-memory comparison.
    b.my_notes.put("2032-07-12 15:00:00", "One more")
    b.memory._save()
    b.pipelines._save()
    phone._save()
    # A friend switches to a Claude-only setup. Neither account is contacted.
    config.save_settings({"codex": {"enabled": False}, "claude": {"enabled": True}}, tmp_path)
    wanted.update({"codex.enabled": False, "claude.enabled": True})
    again = test_known.build(tmp_path, config.load_config(path))
    assert [n.text for n in again.my_notes.notes()] == ["One more", "梨", "Café\nline two"]
    assert again.memory.facts == b.memory.facts and again.memory.waiting == b.memory.waiting and again.memory.paused
    assert again.pipelines.items == b.pipelines.items
    assert again.phone.phones == phone.phones and again.phone.alerts.off == phone.alerts.off
    assert {k: value(again.cfg.raw, k) for k in wanted} == wanted
    check_bells(again, w, version)


def check_bells(brain, w, version):
    bells, jobs = brain.reminders, brain.repeats
    bells.now = jobs.now = lambda: NOW
    assert [(r.kind, r.what) for r in bells.take_due()] == [("reminder", "zqreminders café"), ("timer", "tea")]
    assert bells.take_due() == []
    said = []
    jobs.remind = said.append
    jobs.step()
    jobs.step()
    assert len(said) == 1 and "oats" in said[0]
    later = lambda: NOW + timedelta(days=1)
    bells = Reminders(w / ".jarvis_reminders.json", now=later)
    assert [r.kind for r in bells.take_due()] == ["alarm"]
    assert bells.arrived("school") == (["A reminder: zqreminders bag."] if number(version) >= (1, 4, 1) else [])
    evening = lambda: NOW + timedelta(days=1, hours=4)
    assert [r.kind for r in Reminders(bells.path, now=evening).take_due()] == ["trip"]
    assert not Reminders(bells.path, now=evening).items
    jobs = Repeats(w / ".jarvis_repeats.json", now=later)
    jobs.remind = said.append
    jobs.step()  # day off
    assert len(said) == 1 and jobs.items[1].paused
    jobs.now = lambda: NOW + timedelta(days=2)
    jobs.step()
    assert len(said) == 2 and "oats" in said[1]


def test_good_bells_on_both_sides_of_a_bad_row_survive_two_restarts(tmp_path):
    path = tmp_path / ".jarvis_reminders.json"
    row = dict(kind="timer", due=NOW.isoformat(), what="oats")
    rows = [row, dict(row, due="bad date"), dict(row, due=NOW.isoformat() + "+03:00"),
            dict(row, kind="place", due="not a place"), dict(row, what=123), dict(row, what="tea")]
    path.write_text(json.dumps(rows))
    with unreadable.collecting():
        Reminders(path)
        assert "reminders" in unreadable.notice() and not unreadable.notice()
    assert json.loads(path.with_suffix(".unreadable").read_bytes()) == rows
    assert [r.what for r in Reminders(path, now=lambda: NOW).take_due()] == ["oats", "tea"]
    assert not Reminders(path, now=lambda: NOW).take_due()


def test_bad_repeat_does_not_kill_the_next_bell_or_run_a_job(tmp_path):
    from old_copies import workspace
    path = tmp_path / ".jarvis_repeats.json"
    bell = workspace("1.0.0", tmp_path)["repeats"][0]
    rows = [dict(bell, id="b", rule={"at": ["28:01"], "days": [0]}), dict(bell, id="c", kind="do"), bell]
    path.write_text(json.dumps(rows))
    Repeats(path)
    assert json.loads(path.with_suffix(".unreadable").read_bytes()) == rows
    said = []
    for _ in range(2):
        jobs = Repeats(path, now=lambda: NOW)
        jobs.remind = said.append
        jobs.do = lambda *a: pytest.fail("no action from a damaged queue")
        jobs.step()
    assert len(said) == 1 and "oats" in said[0]


def test_two_damaged_files_keep_both_originals_and_report_once(tmp_path, capsys):
    path = tmp_path / ".jarvis_reminders.json"
    for bad in (b"[first private words", b"\xffsecond"):
        path.write_bytes(bad)
        with unreadable.collecting():
            bells = Reminders(path)
            assert not bells.items
            line = unreadable.notice()
            assert "reminders" in line and "private" not in line and not unreadable.notice()
        bells.handle("set a timer for ten minutes")
    assert {p.read_bytes() for p in tmp_path.glob("*.unreadable")} == {b"[first private words", b"\xffsecond"}
    assert "private" not in capsys.readouterr().out
    assert len(Reminders(path).items) == 1


def test_if_no_copy_can_be_made_leave_the_only_copy_alone(tmp_path, monkeypatch):
    path = tmp_path / ".jarvis_reminders.json"
    path.write_bytes(b"broken")
    monkeypatch.setattr(unreadable.os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError()))
    with pytest.raises(unreadable.CannotKeep, match="left the original alone"):
        Reminders(path)
    assert path.read_bytes() == b"broken" and list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("file", ["config.yaml", "settings.yaml"])
@pytest.mark.parametrize("bad", [b"- not a mapping", b"phone: [", b"\xff", b"phone: {enabled: 'perhaps'}"])
def test_never_start_on_permissive_defaults_or_clobber_settings(tmp_path, file, bad):
    path = tmp_path / "config.yaml"
    shutil.copyfile(config.ROOT / "config.yaml", path)
    (tmp_path / file).write_bytes(bad)
    for _ in range(2):
        with pytest.raises(ValueError, match=file):
            config.load_config(path)
    assert (tmp_path / file).read_bytes() == bad
    assert [p.read_bytes() for p in tmp_path.glob("*.bad")] == [bad]


def test_text_edited_in_windows_and_unreadable_notes(tmp_path):
    from jarvis.actions.pc import ActionError
    from jarvis.my_notes import MyNotes
    from jarvis.notes import Notes

    contacts = tmp_path / "contacts.md"
    contacts.write_text("- Nilo Vale: 079 555 1234", encoding="utf-16")
    assert Contacts(contacts, country="962").all()[0].phone == "962795551234"
    notes = Notes(tmp_path / "notes.md")
    notes.path.write_text("# People\r\n- Nilo Vale, café owner", encoding="utf-16")
    assert "Nilo Vale" in notes.names()
    notes.add("People", "Fera Vale", "engineer")
    assert "café owner" in notes.text() and "Fera Vale" in notes.names()
    own = MyNotes(tmp_path / "My notes.txt")
    for path in (own.path, notes.path, contacts):
        path.write_bytes(b"\x81\xff private")
    assert not notes.text() and not Contacts(contacts).all()
    with pytest.raises(ActionError, match="left it alone"):
        own.put("2032-07-12 10:00:00", "later")
    for path in (own.path, notes.path, contacts):
        assert path.read_bytes() == path.with_name(path.name + ".bad").read_bytes() == b"\x81\xff private"


@pytest.mark.parametrize("broken", [{"button": ""}, {"place": False}, {"place": "yes"}, {"car": True}, {"key": 7}])
def test_a_damaged_shortcut_never_becomes_another_way_in(tmp_path, broken):
    from old_copies import workspace
    from jarvis.phone import Phone
    data = workspace("1.5.0", tmp_path)["phone"]
    data["phones"][-1].update(broken)
    path = tmp_path / ".jarvis_phone.json"
    path.write_text(json.dumps(data))
    phone = Phone(path)
    assert not phone.phones
    assert not any(phone.knows(PLACE, **how) for how in ({}, {"place": True}, {"button": True}))
    assert json.loads((tmp_path / ".jarvis_phone.json.bad").read_bytes()) == data


def test_damaged_send_lists_are_not_partially_authorised(tmp_path):
    from old_copies import workspace
    from jarvis.busy_replies import BusyReplies
    from jarvis.hands_free import HandsFree
    from jarvis.later import Later
    data = workspace("1.5.0", tmp_path)
    for name, cls in [("hands_free", HandsFree), ("busy_replies", BusyReplies), ("later", Later)]:
        path = tmp_path / f".jarvis_{name}.json"
        rows = data["later"] if name == "later" else data["busy_replies"]["people"]
        partial = [rows[0], None]
        raw = partial if name == "later" else dict(data["busy_replies"], people=partial)
        path.write_text(json.dumps(raw))
        loaded = cls(None, path)
        assert not (loaded.items if name == "later" else loaded.people)
        assert json.loads(next(tmp_path.glob(f".jarvis_{name}.*")).read_bytes()) == raw


def test_before_startup_only_registered_files_are_considered(tmp_path):
    other = tmp_path / ".jarvis_unrelated.json"
    other.write_text("{")
    path = tmp_path / ".jarvis_cache.json"
    path.write_bytes(b"\xff")
    with unreadable.collecting():
        unreadable.check_workspace(tmp_path)
        assert unreadable.notice()
    assert path.with_name(path.name + ".bad").read_bytes() == b"\xff"
    assert other.read_text() == "{"
    guard = tmp_path / ".jarvis_guard.json"
    guard.write_text("{")
    with pytest.raises(unreadable.CannotKeep):
        unreadable.check_workspace(tmp_path)
    assert guard.read_text() == guard.with_name(guard.name + ".bad").read_text() == "{"


def test_setup_and_bookmarks_are_copied_before_the_next_save(tmp_path):
    from jarvis.aloud import Aloud

    setup = tmp_path / "setup.json"
    book = tmp_path / "reading/places.json"
    book.parent.mkdir()
    setup.write_bytes(b'{"answers":')
    book.write_bytes(b'{"books": {"bad": 4}}')
    with unreadable.collecting():
        welcome.keep(tmp_path, installed=[])
        Aloud(book.parent).save()
        line = unreadable.notice()
        assert "setup" in line and "bookmarks" in line
    assert (tmp_path / "setup.json.bad").read_bytes() == b'{"answers":'
    assert (book.parent / "places.json.bad").read_bytes() == b'{"books": {"bad": 4}}'
    assert welcome.kept(tmp_path) == {"installed": []} and json.loads(book.read_bytes())["books"] == {}


def test_do_not_restart_learning_from_damaged_preferences(tmp_path):
    from jarvis.habits import Habits
    from jarvis.memory import Memory

    memory, habits = tmp_path / ".jarvis_memory.json", tmp_path / ".jarvis_habits.json"
    for path in (memory, habits):
        path.write_bytes(b'{"unfinished"')
    for _ in range(2):
        assert Memory(memory).paused and not Habits(None, habits).noticing
    assert (tmp_path / ".jarvis_memory.json.bad").read_bytes() == habits.with_suffix(".unreadable").read_bytes() == b'{"unfinished"'


def test_wrong_types_never_widen_whatsapp_or_send_permissions(tmp_path):
    from jarvis.hands_free import HandsFree
    from jarvis.later import Later
    from old_copies import workspace

    data = workspace("1.5.0", tmp_path)
    path = tmp_path / ".jarvis_whatsapp.json"
    path.write_text(json.dumps(dict(data["whatsapp"], anyone="false")))
    assert not Alerts(None, path).on
    person = HandsFree._new("Fera", "test@lid", "Jarvis", NOW, None)
    person["out"] = [None]
    hands = tmp_path / ".jarvis_hands_free.json"
    hands.write_text(json.dumps({"people": [person]}))
    assert not HandsFree(None, hands).people
    later = tmp_path / ".jarvis_later.json"
    data["later"][-1]["ask"] = 0
    later.write_text(json.dumps(data["later"]))
    assert not Later(None, later).items
    assert len(list(tmp_path.glob("*.bad"))) == 2 and later.with_suffix(".unreadable").exists()


def test_second_start_can_still_see_the_older_copies(tmp_path):
    from jarvis.known import _copies
    from types import SimpleNamespace

    cfg = config.load_config()
    cfg.codex["workspace"] = str(tmp_path)
    path = tmp_path / ".jarvis_cache.json"
    path.write_bytes(b"[]")
    ResponseCache(path).clear()
    copy, = _copies(SimpleNamespace(cfg=cfg))
    assert copy.read_bytes() == b"[]"


def test_a_damaged_linked_queue_recovers_a_missing_bell_without_restarting_actions(tmp_path):
    from jarvis.shared import Jobs, Shared
    from old_copies import workspace

    path = tmp_path / ".jarvis_repeats.json"
    a, b = workspace("1.0.0", tmp_path)["repeats"]
    path.write_text(json.dumps([a, dict(b, paused=False), dict(a, id="c", kind="do", what="open calculator")]))
    link = Shared(tmp_path / ".jarvis_shared.json", tmp_path / "shared-memory")
    old = Repeats(path, now=lambda: NOW)
    link.parts = [Jobs(old, link.me)]
    assert link._look_here(1)
    path.write_text(json.dumps([a, None]))
    again = Repeats(path, now=lambda: NOW)
    link.parts = [Jobs(again, link.me)]
    link._look_here(2)
    assert sorted((j.id, j.paused) for j in again.items) == [("a1", False), ("a2", False), ("c", True)]
    assert len(Repeats(path, now=lambda: NOW).items) == 3


@pytest.mark.parametrize("store, bad", [
    ("guard", {"wrong": "many"}), ("my_voice", {"prints": ["!"]}),
    ("my_voice", {"anyone_until": "NaN"}), ("my_voice", {"anyone_until": float("inf")}),
    ("screen_share", {"on": True, "boot": "unknown"}), ("shared", {"records": {"jobs": {"a": {}}}}),
])
def test_a_valid_json_wrapper_cannot_hide_a_broken_restriction(tmp_path, store, bad):
    path = tmp_path / f".jarvis_{store}.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(unreadable.CannotKeep, match="privacy settings"):
        unreadable.check_workspace(tmp_path)
    assert path.read_bytes() == path.with_name(path.name + ".bad").read_bytes()


def test_an_unreadable_recording_survives_a_new_one(tmp_path):
    from jarvis.recorded_voice import RecordedVoice, WIDTH
    import numpy as np

    path = tmp_path / ".jarvis_recorded_voice.npz"
    path.write_bytes(b"a damaged archive")
    with unreadable.collecting():
        voice = RecordedVoice(tmp_path, path)
        assert not voice.here and "recorded voice" in unreadable.notice()
    voice._voice = dict(row=np.ones(WIDTH, np.float32), gain=1.0, made=5.0)
    voice._save()
    assert RecordedVoice(tmp_path, path).made == 5.0
    assert (tmp_path / ".jarvis_recorded_voice.npz.bad").read_bytes() == b"a damaged archive"


def test_a_lone_surrogate_does_not_prevent_saving_a_queue_after_restart(tmp_path):
    from jarvis.background import Background

    path = tmp_path / "queue.json"
    job = dict(state="waiting", asked=NOW.isoformat(), request="notes \ud800")
    path.write_text(json.dumps([job]))
    queue = Background(path=path, user="sir", quiet_from="23:00", quiet_until="07:00")
    queue.jobs[0]["state"] = "done"
    queue._save()
    assert json.loads(path.read_bytes()) == [dict(job, state="done")]


@pytest.mark.parametrize("missing", ["ask", "mine"])
def test_a_missing_send_permission_never_turns_into_an_automatic_send(tmp_path, missing):
    from jarvis.later import Later
    from old_copies import workspace

    path = tmp_path / ".jarvis_later.json"
    rows = workspace("1.0.0", tmp_path)["later"]
    rows[-1].update(ask=missing == "ask", mine=missing == "ask")
    del rows[-1][missing]
    path.write_text(json.dumps(rows))
    assert not Later(None, path).items
    assert json.loads(path.with_suffix(".unreadable").read_bytes()) == rows


@pytest.mark.parametrize("bad", [
    "phone: {enabled: false}\nphone: {remote: true}",
    "phone: {remote: false, remote: true}",
])
def test_repeated_settings_cannot_silently_drop_a_phone_restriction(tmp_path, bad):
    (tmp_path / "settings.yaml").write_text(bad)
    phone = config.read_settings(tmp_path)["phone"]
    assert False in phone.values() and (phone.get("enabled") is False or phone["remote"] is False)


@pytest.mark.parametrize("text,got", [
    ("messages:\n  # nothing yet\n", {}), ("phone: {remote: 'no'}\nguard: {enabled: 1}", {"phone": {"remote": False}, "guard": {"enabled": True}}),
    ("voice: {speech_speed: 1.2}\nvoice: {barge_in: false}", {"voice": {"speech_speed": 1.2, "barge_in": False}}),
    ("voice: {speech_speed: 1.2}\nvoice:\n", {"voice": {"speech_speed": 1.2}})])
def test_settings_written_by_hand_that_always_worked_still_do(tmp_path, text, got):
    (tmp_path / "settings.yaml").write_text(text)
    assert config.read_settings(tmp_path) == got


def test_he_says_which_setting_is_wrong(tmp_path):
    (tmp_path / "settings.yaml").write_text("phone: {remote: perhaps}")
    with pytest.raises(ValueError, match="phone.remote has to be true or false"):
        config.read_settings(tmp_path)


@pytest.mark.parametrize("damage", ["missing pause", "restored action"])
def test_restart_does_not_run_an_action_without_a_valid_local_schedule(tmp_path, damage):
    from old_copies import workspace

    path = tmp_path / ".jarvis_repeats.json"
    bell, _ = workspace("1.0.0", tmp_path)["repeats"]
    job = dict(bell, id="b", kind="do", what="Open Calculator")
    if damage == "missing pause":
        del job["paused"]
    else:
        job["restored"] = True  # only reminders and alarms can come from a portable backup
    path.write_text(json.dumps([bell, job]))
    calls = []
    jobs = Repeats(path, now=lambda: NOW)
    reminders = []
    jobs.remind = reminders.append
    jobs.do = lambda *args: calls.append(args) or {}
    jobs.step()
    assert len(reminders) == 1 and not calls and all(item.kind != "do" for item in jobs.items)
    assert json.loads(path.with_suffix(".unreadable").read_bytes()) == [bell, job]


@pytest.mark.parametrize("bad", [{"id": ""}, {"id": "other/receipt"}, {"id": "a1"}, {"app": "unknown"}])
def test_later_needs_distinct_local_receipts_and_a_known_app(tmp_path, bad):
    from jarvis.later import Later
    from old_copies import workspace

    path = tmp_path / ".jarvis_later.json"
    rows = workspace("1.5.0", tmp_path)["later"]
    rows[1].update(bad)
    path.write_text(json.dumps(rows))
    assert not Later(None, path).items
    assert json.loads(path.with_suffix(".unreadable").read_bytes()) == rows
