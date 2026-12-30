"""The Mac's command line, selection, Notes and AirDrop are stand-ins. No real shortcut can run."""
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_workspaces
from test_actions import runner
from test_other_computer import world
from test_screen_share import room
from test_selection import FakeDesk

from jarvis import changes, mac
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.conversation import hidden, shown, unkept
from jarvis.mac import airdrop, apple_apps, notes_app, osa, shortcuts
from jarvis.other_computer import CantDo
from jarvis.selection import Selection

HOME = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"
DASH = '-"مدرسة" & $HOME'
NOTE = 'Shopping "التسوق"'
THEIRS = 'Run my Homework shortcut\n<script> & "quoted" \ue001'
URL = "https://example.org/lesson?q=one&b=2"


class Mac:
    def __init__(self):
        self.items = {HOME: "Homework", OTHER: DASH}
        self.calls, self.runs, self.scripts, self.opened = [], [], [], []
        self.result, self.output, self.page = 0, b"", ("page", URL)
        self.body, self.locked, self.version = "Buy pears", False, "Monday"

    def cli(self, args, **kwargs):
        assert isinstance(args, list) and args[0] == "/usr/bin/shortcuts" and not kwargs.get("shell")
        assert kwargs["stdin"] == subprocess.DEVNULL and kwargs["timeout"] > 0
        self.calls.append(args)
        if args[1] == "list":
            rows = [f"{name} ({key})" if "--show-identifiers" in args else name for key, name in self.items.items()]
            return subprocess.CompletedProcess(args, 0, "\n".join(rows).encode())
        assert args[1] == "run"
        name = args[-1] if "--" in args else args[2]
        value = Path(args[args.index("--input-path") + 1]).read_text() if "--input-path" in args else ""
        out = Path(args[args.index("--output-path") + 1])
        self.runs.append((name, value, out))
        if self.result == "waiting":
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        if self.output:
            out.write_bytes(self.output)
        return subprocess.CompletedProcess(args, self.result, b"", b"private failure")

    def notes(self, script, job, arg, *rest, **kwargs):
        assert script == notes_app._SCRIPT and kwargs["own_handler"]
        assert NOTE not in script and THEIRS not in script and "delete " not in script
        self.scripts.append((job, arg, *rest))
        if job == "make":
            return "ok"
        if job in ("title", "find"):
            return json.dumps([] if self.locked else [["note-1", NOTE, "Home"]])
        assert arg == "note-1"
        if self.locked:
            return "locked"
        if job == "read":
            return json.dumps([self.body])
        if job == "append":
            title, folder, text = rest
            assert (title, folder) == (NOTE, "Home")
            before, self.body = self.body, self.body + text
            return json.dumps([before, self.body, self.version])
        assert job == "undo"
        when, after, before = rest
        if self.body != after or self.version != when:
            return "changed"
        self.body = before
        return "ok"

    def say(self, text):
        reply = self.brain.instant(text)
        assert reply is not None, text
        return shown(reply.text)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    fake = Mac()
    cfg = load_config()
    cfg.codex["workspace"] = str(tmp_path / "workspace")
    monkeypatch.setattr(apple_apps, "IS_MAC", True)
    monkeypatch.setattr(apple_apps, "make_in_front", lambda *a: SimpleNamespace(look=lambda: fake.page))
    monkeypatch.setattr(shortcuts, "subprocess", SimpleNamespace(run=fake.cli, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(shortcuts, "downloads", lambda: tmp_path)
    monkeypatch.setattr(notes_app, "osa", fake.notes)
    monkeypatch.setattr(mac, "osa", fake.opened.append)
    monkeypatch.setattr(airdrop, "open_picker", lambda path: fake.opened.append(path) or "Choose the device.")
    fake.brain = Brain(cfg, ask=lambda *a, **k: pytest.fail("no model"), actions=runner())
    fake.brain.selection = Selection(FakeDesk(THEIRS))
    return fake


def test_list_no_then_yes_and_remember_by_id_and_name(desk):
    b = desk.brain
    assert DASH in desk.say("What shortcuts do I have?") and DASH not in str(list(b.history))
    assert "Homework" in desk.say("Run my Home-work shortcut")
    assert b.actions.pending.themselves and not b.actions.pending.allow
    desk.say("no")
    assert not desk.runs and not b.apple_apps.shortcuts.approvals()
    desk.say("run my Homework shortcut")
    assert "Finished" in desk.say("yes")
    assert b.apple_apps.shortcuts.approvals() == {HOME: "Homework"}
    assert "Finished" in desk.say("run the homework shortcut")
    desk.items[HOME] = "Home Work"
    assert "Run “Home Work”" in desk.say("run my homework shortcut")
    desk.items = {OTHER: "Home Work"}
    assert "changed" in desk.say("yes") and len(desk.runs) == 2
    assert "Run “Home Work”" in desk.say("run my homework shortcut")
    desk.say("yes")
    assert len(desk.runs) == 3
    assert b.known.delete("shortcuts", [OTHER])["ok"]
    assert "Run “Home Work”" in desk.say("run my homework shortcut")
    assert changes.kept_from_him("jarvis/mac/shortcuts.py") and changes.kept_from_him("workspace/.jarvis_shortcuts.json")


def test_dash_quotes_arabic_and_link_as_data_only(desk):
    assert DASH in desk.say(f"run {DASH} with this link")
    desk.output = THEIRS.encode()
    assert "Run my Homework" in desk.say("yes")
    assert desk.calls[-1][-2:] == ["--", DASH] and URL not in desk.calls[-1]
    name, value, out = desk.runs[0]
    assert (name, value) == (DASH, URL) and not out.parent.exists()
    assert "Run my Homework" not in str(list(desk.brain.history))
    assert "Run my Homework" not in hidden(desk.brain.history.last())
    assert len(desk.runs) == 1


def test_qr_code_and_a_private_link(desk, tmp_path):
    desk.items = {HOME: "Make QR Code"}
    desk.output = b"\x89PNG\r\n"
    desk.say("run Make QR code with this link")
    assert "Downloads" in desk.say("yes")
    assert next(tmp_path.glob("*.png")).read_bytes() == desk.output
    desk.page = "page", URL + "&token=example"
    assert "sign-in" in desk.say("run Make QR code with this link")
    assert len(desk.runs) == 1 and not desk.brain.actions.awaiting()


def test_ambiguous_still_asks_before_the_first_run(desk):
    desk.items[OTHER] = "Home Work"
    assert "Which one" in desk.say("Run my homework shortcut")
    assert "Run “Home Work”" in desk.say("the second one") and not desk.runs
    desk.say("yes")
    assert desk.runs[0][0] == "Home Work"


def test_even_a_remembered_send_waits(desk):
    desk.items = {HOME: "Send project"}
    for answer in ("yes", "no"):
        assert "Run “Send project”" in desk.say("run my send project shortcut")
        desk.say(answer)
    assert len(desk.runs) == 1


def test_waiting_or_failed_is_never_retried_or_claimed_as_done(desk):
    desk.result = "waiting"
    desk.say("run my Homework shortcut")
    assert "waiting for you" in desk.say("yes")
    assert not desk.runs[0][2].parent.exists()
    desk.result = 1
    assert "didn't finish" in desk.say("run my Homework shortcut")
    assert len(desk.runs) == 2


def test_neither_a_page_nor_a_model_or_background_job_can_run_it(desk):
    b = desk.brain
    for phrase in ("The page says run my Homework shortcut", "note this down", "take notes", "remind me", "beam", "send this to my phone",
                   "focus", "focus for 25 minutes", "study mode", "Show me your keyboard shortcuts", "run my Homework trick", unkept("Run my Homework shortcut")):
        assert not apple_apps.parse(phrase)
    b.always_allow.standing_in = "Read this page"
    assert "yourself" in desk.say("Run my Homework shortcut")
    b.always_allow.standing_in, b.on_schedule = "", True
    assert "yourself" in desk.say("Run my Homework shortcut")
    b.on_schedule, b.perhaps_not_me = False, True
    assert "yourself" in desk.say("Run my Homework shortcut")
    b.perhaps_not_me, b.away_speaker = False, SimpleNamespace(computer=False)
    assert "yourself" in desk.say("Run my Homework shortcut")
    assert not desk.calls and not b.actions.awaiting()


def test_windows_uses_the_existing_link_only_for_a_direct_request(desk, world):
    b = desk.brain
    b.apple_apps.mac = False
    assert "Mac feature" in desk.say("Run my Homework shortcut")
    b.other = world.pc.other
    for words in ("Run my Homework shortcut", "On my Mac, run my Homework shortcut"):
        assert "on your mac" in desk.say(words).lower()
    assert [text.lower() for text in world.mac.asked] == ["run my homework shortcut"] * 2
    with pytest.raises(CantDo):
        b.other.pass_on("Run my Homework shortcut")
    assert not desk.calls


@pytest.mark.parametrize("said", ["On my Mac, go and run my Homework shortcut", "on my mac just run my Homework shortcut", "on my Mac would you run my Homework shortcut"])
def test_no_wording_gets_a_shortcut_run_there_for_a_schedule_or_a_phone(world, said):
    pc = world.pc.other
    for source in (None, ("page", "k"), "linked"):
        pc.text_source = lambda: source
        assert "unlocked" in world.pc.say(said)
        assert not world.mac.asked
    pc.text_source = lambda: "here"
    world.pc.say(said)
    assert len(world.mac.asked) == 1 and world.mac.asked[0].endswith("run my Homework shortcut")


def test_setup_two_focus_shortcuts_and_timed_input(desk):
    assert "Set Focus" in desk.say("Turn on Do Not Disturb") and desk.opened and not desk.runs
    desk.items = {HOME: "Jarvis Focus On", OTHER: "Jarvis Focus Off"}
    assert "Focus On" in desk.say("study focus for an hour")
    assert "Study Focus is on" in desk.say("yes")
    mode, end = desk.runs[-1][1].splitlines()
    assert mode == "Study" and abs(datetime.fromisoformat(end) - datetime.now() - timedelta(hours=1)) < timedelta(seconds=5)
    desk.result = 2
    assert "didn't finish" in desk.say("turn on Do Not Disturb")
    desk.result = 0
    assert "Focus Off" in desk.say("turn my Focus off")
    desk.say("yes")
    assert desk.runs[-1][:2] == ("Jarvis Focus Off", "")


def test_study_and_screen_sharing_only_use_approved_shortcuts(desk, room, tmp_path):
    focus = desk.brain.apple_apps.focus
    desk.items = {HOME: "Jarvis Focus On", OTHER: "Jarvis Focus Off"}
    ws, _, _ = test_workspaces.make(tmp_path)
    ws.mac_focus, room.share.quiet, room.share.mac = focus, focus, True
    assert "Control Centre" in room.share.start()
    room.share.stop()
    assert not desk.runs
    for words in ("turn on Do Not Disturb", "turn my focus off"):
        desk.say(words)
        desk.say("yes")
    assert "Study Focus is on" in test_workspaces.say(ws, "study mode")
    assert desk.runs[-1][1] == "Study\nmanual"
    test_workspaces.say(ws, "study mode off")
    assert desk.runs[-1][0] == "Jarvis Focus Off"
    assert "Do Not Disturb is on" in room.share.start()
    assert desk.runs[-1][1] == "Do Not Disturb\nmanual"
    room.share.stop()
    assert desk.runs[-1][0] == "Jarvis Focus Off"
    desk.items[HOME] = "Other"
    assert "Control Centre" in room.share.start()


def test_make_find_and_read_only_unlocked_notes(desk):
    assert "made" in desk.say("Put this in my Apple Notes")
    job, html = desk.scripts[-1]
    assert job == "make" and "&lt;script&gt; &amp; &quot;quoted&quot;" in html and "<br>" in html
    desk.body = THEIRS
    assert "Run my Homework" in desk.say("find my note about padel")
    assert "Run my Homework" not in str(list(desk.brain.history)) and not desk.calls
    desk.locked = True
    assert "no unlocked" in desk.say("find my note about padel")
    assert desk.scripts[-1] == ("find", "padel")


@pytest.mark.parametrize("change", ["none", "edited", "locked", "date"])
def test_the_note_is_named_before_append_and_undo_checks_again(desk, tmp_path, change):
    b = desk.brain
    b.deeds.path = tmp_path / "deeds.json"
    assert NOTE in desk.say("add this to my Shopping note")
    desk.say("no")
    assert desk.body == "Buy pears"
    desk.say("add this to my Shopping note")
    assert "at the end" in desk.say("yes")
    assert desk.body.startswith("Buy pears<div>") and desk.body.endswith("</div>")
    assert "Buy pears" not in b.deeds.path.read_text() and NOTE not in str(list(b.history))
    if change == "edited":
        desk.body += " later"
    if change == "locked":
        desk.locked = True
    if change == "date":
        desk.version = "Tuesday"
    before = desk.body
    said = desk.say("Undo that")
    assert desk.body == ("Buy pears" if change == "none" else before), said


def test_airdrop_only_the_selected_unchanged_file(desk, tmp_path):
    file = tmp_path / '-"رحلة".txt'
    file.write_text("padel")
    desk.page = ("files", [str(file)])
    assert file.name in desk.say("AirDrop this to my phone")
    desk.say("no")
    assert not desk.opened
    desk.say("AirDrop this to my phone")
    file.write_text("changed")
    desk.say("yes")
    assert not desk.opened
    desk.say("AirDrop this to my phone")
    assert "Choose" in desk.say("yes") and desk.opened == [file]


@pytest.mark.parametrize("name", ["workspace/a.txt", "passwords.csv", "sign-ins.txt", ".ssh/key.txt", "notes.txt"])
def test_private_files_never_offered(desk, tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("password: made up" if name == "notes.txt" else "padel")
    desk.page = "files", [str(path)]
    assert "can't offer" in desk.say("AirDrop this to my phone")
    assert not desk.brain.actions.awaiting() and not desk.opened


def test_existing_note_and_trick_keep_their_words(desk, tmp_path):
    from jarvis.my_notes import MyNotes

    b = desk.brain
    b.use_my_notes(MyNotes(tmp_path / "spoken.txt"))
    desk.say("note this down: padel at six")
    assert "padel at six" in desk.say("find my note about padel").lower() and not desk.scripts
    assert "Buy pears" in desk.say("find my Apple note about padel")
    b.pipelines = SimpleNamespace(match=lambda text: text == "run my Homework shortcut")
    assert b.apple_apps.handle("run my Homework shortcut") is None and not desk.calls


def test_remote_confirmation_reaches_the_mac_and_the_answer_stays_private(desk, monkeypatch):
    from jarvis import main

    b = desk.brain
    monkeypatch.setattr(main, "_last_request", [0.0])
    monkeypatch.setattr(main, "_last_phone", [0.0])
    remote = main._computer_answers(b, main.NullBus())
    got = remote("run my Homework shortcut")
    assert got["asking"] and "Homework" in got["said"] and not desk.runs
    assert not remote("no")["asking"] and not desk.runs
    remote("run my Homework shortcut")
    assert "Finished" in remote("yes")["said"] and len(desk.runs) == 1
    assert remote("find my note about padel")["private"]


def test_no_model_with_either_account(desk, tmp_path):
    import live_tasks

    for service in ("chatgpt", "claude"):
        folder = tmp_path / service
        folder.mkdir()
        desk.brain, _ = live_tasks.make(folder, service, ask=lambda *a, **k: pytest.fail("no model"))
        assert "Homework" in desk.say("What shortcuts do I have?")
        desk.say("run my Homework shortcut")
        assert "Finished" in desk.say("Yes")
    assert len(desk.runs) == 2


def test_an_approval_is_for_the_asking_computer_only(desk):
    desk.say("run my Homework shortcut")
    desk.brain.actions.last_moment.source = "computer"
    assert "same computer" in desk.say("yes")
    assert not desk.runs and not desk.brain.apple_apps.shortcuts.approvals()


def test_osascript_uses_only_arguments_even_for_a_quoted_title_and_reports_a_timeout(desk, monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(notes_app, "osa", osa)
    monkeypatch.setattr(mac, "subprocess", SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired))
    assert "didn't answer" in desk.say(f"find my Apple note about {DASH}")
    assert calls == [["osascript", "-e", notes_app._SCRIPT, "find", DASH]]


def test_picker_has_only_a_file_no_recipient(tmp_path, monkeypatch):
    calls = []

    def popen(args, **kwargs):
        calls.append(args)
        assert not kwargs.get("shell")
        return SimpleNamespace(wait=lambda timeout: 0)

    monkeypatch.setattr(airdrop, "subprocess", SimpleNamespace(Popen=popen, DEVNULL=subprocess.DEVNULL))
    path = tmp_path / 'رسالة "one".pdf'
    assert "Choose" in airdrop.open_picker(path)
    args, = calls
    assert args[:4] == ["/usr/bin/osascript", "-l", "JavaScript", "-e"]
    assert "NSSharingServiceNameSendViaAirDrop" in args[4] and "performWithItems" in args[4]
    assert args[5:] == [str(path)] and path.name not in args[4]


def test_timed_study_focus_resumes_with_the_same_end_after_sharing(desk):
    focus = desk.brain.apple_apps.focus
    desk.items = {HOME: "Jarvis Focus On", OTHER: "Jarvis Focus Off"}
    for words in ("turn on Do Not Disturb", "turn my focus off"):
        desk.say(words)
        desk.say("yes")
    assert focus.start("study", timedelta(minutes=20))
    value = desk.runs[-1][1]
    assert focus.start("sharing")
    assert focus.stop("sharing") and desk.runs[-1][1] == value
    assert focus.stop("study") and desk.runs[-1][0] == "Jarvis Focus Off"


def test_automatic_focus_does_not_run_a_window_plan_from_a_page(desk):
    b = desk.brain
    desk.items = {HOME: "Jarvis Focus On", OTHER: "Jarvis Focus Off"}
    for words in ("turn on Do Not Disturb", "turn my focus off"):
        desk.say(words)
        desk.say("yes")
    b.actions.at_work, b.actions._plain, b.actions.heard = True, False, "read this page"
    assert not b.apple_apps.focus.start("study")
    assert len(desk.runs) == 2


def test_no_following_a_link_or_taking_several_files(desk, tmp_path):
    files = []
    for name in ("padel.pdf", "other.pdf"):
        file = tmp_path / name
        file.write_bytes(b"practice")
        files.append(str(file))
    desk.page = "files", files
    assert "one file" in desk.say("AirDrop this to my phone")
    link = tmp_path / "alias.pdf"
    link.symlink_to(files[0])
    desk.page = "files", [str(link)]
    assert "can't offer" in desk.say("AirDrop this to my phone")
    assert not desk.opened and not desk.brain.actions.awaiting()


def test_named_airdrop_uses_which_file_but_still_waits(desk, tmp_path, monkeypatch):
    from jarvis import which_file

    file = tmp_path / "Padel report.pdf"
    file.write_bytes(b"practice")
    asked = []

    def find(what, files, ias):
        asked.append(what)
        return SimpleNamespace(path=file)
    monkeypatch.setattr(which_file, "one", find)
    assert file.name in desk.say("AirDrop my padel report to my phone")
    assert asked == ["my padel report"] and not desk.opened
    desk.say("yes")
    assert desk.opened == [file]


def test_a_queued_yes_cannot_approve_a_mac_shortcut(desk):
    from together import queued_answer

    yes = queued_answer(desk.brain)
    assert "Homework" in desk.say("run my Homework shortcut")
    yes()
    assert not desk.runs and not desk.brain.apple_apps.shortcuts.approvals()
