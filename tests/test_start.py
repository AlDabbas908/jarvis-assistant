"""Starting him with no window for his text (start.py), and the Terminal window on a Mac (mac/terminal.py). On real ones: tests/live_no_window.py."""
import io
import os
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest

from jarvis import start, supervisor
from jarvis.mac import terminal

ROOT = Path(__file__).resolve().parent.parent
CRASH = ["Loading", "Traceback (most recent call last):", '  File "x.py", line 1', "ValueError: no such voice"]


def test_a_download_is_one_line_and_not_a_hundred():
    t = start.Tail()
    t.read(io.BufferedReader(io.BytesIO(b"Loading\r\n\x1b[32m 10%\r 50%\r 99" + "% é\r".encode())))
    assert t.text() == ["Loading", " 10%", " 50%", " 99% é"] and t.last() == " 99% é"
    t.add("\nDone\r")
    t.add("\nReady")
    assert t.text()[-2:] == ["Done", "Ready"]
    t.add("\n" + "x\n" * 1000)
    assert len(t.text()) == start.LINES


@pytest.mark.parametrize("lines, was_up, crashed, has, hasnt", [
    (CRASH, False, True, "Traceback", "Loading"), (["You said: something private", *CRASH], True, True, "no such voice", "private"),
    (CRASH, False, False, "no such voice", "Loading"), (CRASH, True, False, "code 5", "no such voice"),
    (["Could not find 'codex'"], False, False, "codex", "word"), (["You said: something private"], True, False, "code 5", "private"),
    ([], False, False, "code 5", "x")])
def test_what_is_kept_of_an_error(lines, was_up, crashed, has, hasnt):
    """Never the conversation: this goes into a file."""
    kept = start.why(lines, 5, was_up, crashed=crashed)
    assert has in kept and hasnt not in kept


def test_the_message_is_short():
    assert start.short(start.why(CRASH, 1, True, crashed=True)) == "ValueError: no such voice"
    assert len(start.short("x" * 5000)) == 400


@pytest.mark.parametrize("raw, voice, typed", [({}, {}, False), ({}, {"input_mode": "text"}, True), ({}, {"input_mode": "push_to_talk"}, True), ({"hud": {"enabled": False}}, {}, True)])
def test_where_the_keyboard_is_used_he_keeps_a_window(monkeypatch, tmp_path, raw, voice, typed):
    from jarvis import config

    monkeypatch.setattr(config, "load_config", lambda: types.SimpleNamespace(raw={"known_as": "Nova", **raw}, voice=voice, path=lambda p: tmp_path / p))
    assert start.settings() == ("Nova", typed, tmp_path / "logs")


def test_settings_that_cannot_be_read_are_for_him_to_tell(monkeypatch):
    from jarvis import config

    monkeypatch.setattr(config, "load_config", lambda: 1 / 0)
    assert start.settings() == ("Jarvis", False, ROOT / "logs")


# ---------- the whole of it, with a stand-in for him ----------
@pytest.fixture
def his(monkeypatch, tmp_path):
    """run(code): start one that runs this code. What was said is in .told, and whether the small window came in .windows."""
    did = types.SimpleNamespace(told=[], windows=0, typed=False, pc=tmp_path, press=False)
    real = subprocess.Popen

    class Window:
        def __init__(self, name, tail, over, stop):
            did.windows += 1
            if did.press:
                stop()

        def run(self):
            pass

    def run(code: str, up: bool = False):
        monkeypatch.setattr(start.subprocess, "Popen", lambda args, creationflags=0, **k: real([sys.executable, "-c", code], **k))
        monkeypatch.setattr(supervisor, "_page", lambda root: ("", {"state": "standby"} if up else None))
        return start.main()
    monkeypatch.setattr(start, "ROOT", tmp_path)
    monkeypatch.setattr(start.closed_file, "__defaults__", (tmp_path,))
    monkeypatch.setattr(start.close, "__defaults__", (tmp_path, lambda pid: did.child.kill()))
    monkeypatch.setattr(start.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(start, "settings", lambda: ("Jarvis", did.typed, tmp_path / "logs"))
    monkeypatch.setattr(start, "_shutting_down", lambda: False)
    monkeypatch.setattr(start, "tell", lambda name, reason, logs: did.told.append(reason))
    monkeypatch.setattr(start, "Starting", Window)
    monkeypatch.setattr(start, "SLOW", 0.5)
    did.run = run
    return did


def test_a_goodbye_says_nothing_and_an_error_does(his):
    assert his.run("print('hello')") == 0 and not his.told
    his.run("print('No plan to ask'); import sys; sys.exit(1)")
    supervisor.folder(his.pc).mkdir(parents=True)
    (supervisor.folder(his.pc) / "started").write_text("crashed")
    his.run("raise ValueError('no such voice')")
    assert his.told[0] == "No plan to ask" and his.told[1].endswith("ValueError: no such voice") and not his.windows


def test_a_slow_start_shows_what_he_is_doing_and_a_quick_one_nothing(his):
    his.run("import time; print('Downloading'); time.sleep(1.5)")
    assert his.windows == 1
    his.run("import time; time.sleep(1.5)", up=True)
    assert his.windows == 1


def test_a_lot_of_text_does_not_hold_him_up(his):
    assert his.run("for n in range(20000): print('x' * 60)", up=True) == 0 and not his.told


def test_one_ended_with_the_button_of_another_is_no_error(his):
    (his.pc / "workspace/updates").mkdir(parents=True)
    his.run("from pathlib import Path; Path('workspace/updates/closed').touch(); raise SystemExit(1)")
    assert not his.told and not start.closed_file(his.pc).exists()
    his.run("raise SystemExit(1)")
    assert his.told


def test_closing_ends_the_one_that_has_hung_too(tmp_path):
    """The icon was clicked again: the button is on the second one's window, and the first is what has to go."""
    code = "import sys\nfrom pathlib import Path\nfrom jarvis import supervisor\nprint(supervisor._alone(Path(sys.argv[1])), flush=True)\ninput()"
    hung = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    second = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    ended = []

    def end(pid):  # by number, as it is Python's own that is noted, and in a Windows venv python.exe only starts that one
        ended.append(pid)
        os.kill(pid, signal.SIGTERM)
    try:
        assert hung.stdout.readline().strip() == b"True"
        start.close(second, tmp_path, end)
        assert ended[0] == second.pid and len(ended) == 2 and hung.wait(10) and start.closed_file(tmp_path).exists()
    finally:
        for p in (hung, second):
            p.kill()
            p.wait()


def test_closing_a_first_one_ends_only_that(tmp_path):
    only, ended = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE), []
    start.close(only, tmp_path, lambda pid: (ended.append(pid), only.kill()))
    assert ended == [only.pid] and not start.closed_file(tmp_path).exists()
    supervisor._held.close()


def test_the_icon_starts_him_without_a_window_and_a_mode_keeps_it():
    lines = (ROOT / "run_jarvis.bat").read_text(encoding="utf-8").splitlines()
    quiet = next(n for n, x in enumerate(lines) if "jarvis.start" in x)
    assert lines[quiet].startswith('if "%~1"==""') and lines[quiet].endswith("exit /b") and "python -m jarvis %*" in lines[-1]


# ---------- a Mac ----------
def test_only_the_window_his_icon_opened_is_hidden(monkeypatch):
    ran = []
    monkeypatch.delenv(terminal.WINDOW, raising=False)
    assert not terminal.hide(ran.append)
    monkeypatch.setenv(terminal.WINDOW, '25 to quit')
    assert not terminal.hide(ran.append) and not ran
    monkeypatch.setenv(terminal.WINDOW, "25")
    assert terminal.hide(lambda s: ran.append(s) or "hidden") and "window id 25 to false" in ran[0]
    assert not terminal.hide(lambda s: 1 / 0)  # he goes on


@pytest.mark.parametrize("why", ["he is changing version", "the number is somebody else's by now"])
def test_closing_leaves_the_other_one_alone_when(tmp_path, monkeypatch, why):
    (tmp_path / "workspace/updates").mkdir(parents=True)
    second = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    other = subprocess.Popen([sys.executable, "-c", "input()" + "  # jarvis" * ("version" in why)], stdin=subprocess.PIPE)
    supervisor.pid_file(tmp_path).write_text(str(other.pid))
    if "version" in why:
        supervisor.write(supervisor.folder(tmp_path) / "state.json", {"step": "switching"})
    monkeypatch.setattr(supervisor, "_alone", lambda root: False)
    ended = []
    try:
        start.close(second, tmp_path, lambda pid: (ended.append(pid), second.kill()))
        assert ended == [second.pid] and not start.closed_file(tmp_path).exists()
    finally:
        other.kill()
        other.wait()


def test_what_was_said_to_him_is_not_kept_when_only_his_page_was_missing(his):
    (his.pc / "workspace/updates").mkdir(parents=True)
    his.run("from pathlib import Path; Path('workspace/updates/started').write_text('started'); print('You: my secret'); raise SystemExit(1)")
    assert his.told and "secret" not in his.told[0]


@pytest.mark.parametrize("mark", ["started", "left", ""])
def test_a_page_error_is_not_why_he_vanished(his, mark):
    folder = supervisor.folder(his.pc)
    folder.mkdir(parents=True)
    (folder / "started").write_text(mark)
    his.run("print('Traceback (most recent call last):'); print('ConnectionAbortedError'); print('You: private'); raise SystemExit(5)", up=True)
    assert his.told == ["He was gone without a word (code 5)."]


def test_last_code_is_known_even_without_an_automatic_restart(his):
    from jarvis.convlog import ConversationLog, previous_session
    from test_convlog import lines

    logs = his.pc / "logs"
    ConversationLog(logs).write("session_start")
    supervisor.folder(his.pc).mkdir(parents=True)
    (supervisor.folder(his.pc) / "started").write_text("started")
    his.run("raise SystemExit(5)")
    previous_session(ConversationLog(logs), {})
    assert lines(logs)[-1]["code"] == 5


def test_a_recorded_crash_still_says_why(his):
    folder = supervisor.folder(his.pc)
    folder.mkdir(parents=True)
    (folder / "started").write_text("crashed")
    his.run("raise ValueError('no such voice')", up=True)
    assert his.told[0].endswith("ValueError: no such voice")


@pytest.mark.parametrize("server", ["hud", "phone"])
@pytest.mark.parametrize("error", [ConnectionAbortedError, BrokenPipeError, ConnectionResetError, OSError, ValueError])
def test_only_a_page_hanging_up_is_quiet(server, error, capsys, caplog):
    from jarvis.hud import Server
    from jarvis.phone import Line

    cls = Server if server == "hud" else Line
    try:
        raise error("while answering")
    except Exception:
        cls.__new__(cls).handle_error(None, ("127.0.0.1", 0))
    reported = capsys.readouterr().err + caplog.text
    if issubclass(error, ConnectionError):
        assert not reported
    else:
        assert error.__name__ in reported and "while answering" in reported


@pytest.mark.parametrize("args,same_folder,ours", [
    (["-m", "jarvis"], True, True), (["-m", "jarvis"], False, False),
    (["-m", "jarvis.start"], True, False), (["script.py", "jarvis-notes.txt"], True, False),
])
def test_windows_close_checks_the_reused_pid_belongs_to_this_copy(monkeypatch, tmp_path, args, same_folder, ours):
    import psutil

    other = tmp_path / "other"
    other.mkdir()
    supervisor.folder(tmp_path).mkdir(parents=True)
    supervisor.pid_file(tmp_path).write_text("321")
    process = types.SimpleNamespace(cmdline=lambda: ["python.exe", *args], cwd=lambda: str(tmp_path if same_folder else other))
    monkeypatch.setattr(psutil, "Process", lambda pid: process)
    monkeypatch.setattr(start, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(supervisor, "_alone", lambda root: False)
    ended = []
    start.close(types.SimpleNamespace(pid=123, wait=lambda: None), tmp_path, ended.append)
    assert ended == ([123, 321] if ours else [123])
    assert start.closed_file(tmp_path).exists() == ours
