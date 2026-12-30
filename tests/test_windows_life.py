"""Exercise live_windows_life on Linux. Only processes started here, in a throwaway copy, can be ended."""
import runpy
import shutil
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest

import live_windows_life as live

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("platform,actions,runner", [
    ("linux", "true", "github-hosted"), ("win32", None, "github-hosted"), ("win32", "false", "github-hosted"),
    ("win32", "true", None), ("win32", "true", "self-hosted"), ("win32", "true", "github-hosted-other"),
])
def test_refuses_before_anything_else(monkeypatch, platform, actions, runner):
    for name, value in [("GITHUB_ACTIONS", actions), ("RUNNER_ENVIRONMENT", runner)]:
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(live.tempfile, "TemporaryDirectory", lambda **kw: pytest.fail("touched disk"))
    monkeypatch.setattr(psutil, "process_iter", lambda *a: pytest.fail("looked at processes"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("started a program"))
    with pytest.raises(SystemExit, match="REFUSED"):
        runpy.run_path(live.__file__, run_name="__main__")


def test_failures_do_not_print_paths_or_names(capsys):
    assert not live.report("startup", lambda: (_ for _ in ()).throw(PermissionError(live.USER)))
    assert capsys.readouterr().out == "FAIL startup - PermissionError\n"


# Loaded only in the temporary copy's subprocesses. Shorten the three waits, leave restart decisions to Supervisor.
FAKES = """
import functools, os, sys, threading, time, types
from pathlib import Path
from jarvis import cut_off, supervisor
supervisor.Supervisor = functools.partial(supervisor.Supervisor, waits=(0.05, 0.05, 0.05))
supervisor.sys = cut_off.sys = types.SimpleNamespace(platform="win32", executable=sys.executable, argv=sys.argv)
if os.environ.get(supervisor.KEPT):
    def end():
        for _ in range(6000):
            if Path("control/exit").exists():
                code = int(Path("control/exit").read_text())
                Path("control/exit").unlink()
                os._exit(code)
            time.sleep(0.02)
    threading.Thread(target=end, daemon=True).start()
"""

LAUNCH = """
import ctypes, sys, subprocess
from types import SimpleNamespace
from jarvis import start
ctypes.windll = SimpleNamespace(user32=SimpleNamespace(GetSystemMetrics=lambda n: 0, MessageBoxW=lambda *a: 7))
start.SLOW = 180
start.subprocess = SimpleNamespace(CREATE_NO_WINDOW=0, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT, DEVNULL=subprocess.DEVNULL,
                                   Popen=lambda cmd, **kw: subprocess.Popen([sys.executable, *cmd[1:]], **kw))
sys.exit(start.main())
"""

WINDOWS = """
import json, sys, types
from pathlib import Path
from jarvis import app_icon, with_computer as w
class Shortcut:
    def SetPath(self, path): self.path = path
    def SetWorkingDirectory(self, cwd): self.cwd = cwd
    def SetArguments(self, args): self.args = args
    def SetDescription(self, text): pass
    def SetIconLocation(self, *args): pass
    def QueryInterface(self, what): return self
    def Save(self, path, replace): Path(path).write_text(json.dumps(vars(self)))
    def GetPath(self, flags): return self.path, None
    def GetArguments(self): return self.args
    def GetWorkingDirectory(self): return self.cwd
link = Shortcut()
if Path('control/Jarvis.lnk').exists():
    vars(link).update(json.loads(Path('control/Jarvis.lnk').read_text()))
app_icon._link = lambda path=None: link
w._place = lambda: Path('control/Jarvis.lnk')
w._do = w._windows
w._switched_off = lambda: False
w._switch_on_again = lambda: None
sys.modules["pythoncom"] = types.SimpleNamespace(CoInitialize=lambda: None, CoUninitialize=lambda: None, IID_IPersistFile=1)
sys.executable = str(Path.cwd() / ".venv/Scripts/python.exe")
"""

MAIL = """
import sys, types
from jarvis import actions
from jarvis.actions import outlook
actions.IS_WINDOWS = outlook.IS_WINDOWS = True
actions.IS_MAC = False
outlook._com_init = lambda: None
def missing(*args): raise FileNotFoundError
sys.modules["winreg"] = types.SimpleNamespace(HKEY_LOCAL_MACHINE=1, OpenKey=missing)
sys.modules["win32com.client"] = client = types.SimpleNamespace(Dispatch=None)
sys.modules["win32com"] = types.SimpleNamespace(client=client)
"""


class Local(live.Life):
    delays = (0.05, 0.05, 0.05)

    def install(self, dist):
        self.processes = []
        shutil.copytree(ROOT / "jarvis", self.home / "jarvis", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "config.yaml", self.home / "config.yaml")
        self.quiet.parent.mkdir(parents=True)
        self.quiet.touch()
        (self.home / "sitecustomize.py").write_text(FAKES)
        self.env["PYTHONPATH"] = str(self.home)
        self.python = Path(sys.executable)

    def run(self, code):
        shim = MAIL if "email" in code else WINDOWS
        return super().run(shim + code)

    def launch(self, command, cwd):
        args = ["--with-computer"] if isinstance(command, str) and command.endswith("--with-computer") else []
        p = super().launch([sys.executable, "-c", LAUNCH, *args], cwd)
        self.processes.append(p)
        return p

    def click(self):
        self.launch([], self.home)

    def instances(self):
        return {p.pid for p in self.processes if p.poll() is None}

    def end(self, pid, crash):
        # Only the worker watches this file, even while its fake model is answering.
        path = self.control / "exit"
        path.with_suffix(".part").write_text("5" if crash else "1")
        path.with_suffix(".part").replace(path)

    def stop(self):
        for p in self.processes:
            if p.poll() is None:
                # Let the parent collect the ended child before leaving, even on a machine without an init process.
                self.end(None, crash=False)
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    for child in psutil.Process(p.pid).children(recursive=True):
                        try:
                            child.kill()
                        except psutil.NoSuchProcess:
                            pass
                    p.kill()
            p.wait(timeout=10)
        # A launcher that was only showing its report has no worker to take this. The next one must not obey it.
        (self.control / "exit").unlink(missing_ok=True)
        self.processes.clear()


def test_all_nine_checks_in_a_copy(tmp_path, capsys):
    life = Local(tmp_path)
    try:
        ok = live.checks(life, None)
        output = capsys.readouterr().out
        assert ok and output.count("PASS ") == 9, output
        assert live.USER not in output and str(tmp_path) not in output
    finally:
        life.stop()


def test_a_failed_run_cleans_the_installation_links_and_registry(tmp_path, monkeypatch):
    # The outer cleanup runs here too. No real process list or Windows folders are accessible.
    called = []
    folders = [tmp_path / str(n) for n in range(3)]
    for folder in folders:
        folder.mkdir()

    def missing(*args):
        raise FileNotFoundError

    def open_key(root, name, *args):
        return nullcontext(name) if name == live.APPROVED else missing()

    shell = SimpleNamespace(SHGetFolderPath=lambda hwnd, where, *a: str(folders[where]))
    places = SimpleNamespace(CSIDL_DESKTOPDIRECTORY=0, CSIDL_PROGRAMS=1, CSIDL_STARTUP=2)
    registry = SimpleNamespace(HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, OpenKey=open_key, QueryValueEx=missing,
                               DeleteKey=lambda root, name: called.append(name), DeleteValue=lambda key, name: called.append(name))
    monkeypatch.setitem(sys.modules, "winreg", registry)
    monkeypatch.setitem(sys.modules, "win32com.shell", SimpleNamespace(shell=shell, shellcon=places))
    monkeypatch.setattr(live, "stop_all", lambda: called.append("stop"))
    monkeypatch.setattr(live, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    created = []

    def fail(life, dist):
        life.home.mkdir(parents=True)
        created.append(life.home)
        for folder in folders:
            (folder / "Jarvis.lnk").touch()
        raise live.Failed("interrupted")

    monkeypatch.setattr(live, "checks", fail)
    with pytest.raises(live.Failed, match="interrupted"):
        live.windows(None)
    assert called == ["stop", "stop", live.REGISTRATION, "Jarvis.lnk"]
    assert not created[0].exists() and not any(tmp_path.rglob("*.lnk"))


def test_install_passes_the_whole_accented_folder_and_bounds_a_stalled_install(monkeypatch, tmp_path):
    life = live.Life(tmp_path)
    setup = tmp_path / "Jarvis-Setup.exe"
    setup.touch()
    commands = []
    waits = []

    def wait(timeout):
        waits.append(timeout)
        if len(waits) == 1:
            raise subprocess.TimeoutExpired("installer", timeout)

    def install(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(wait=wait, poll=lambda: None, pid=123)

    monkeypatch.setattr(live, "require_runner", lambda: None)
    monkeypatch.setattr(live, "subprocess", SimpleNamespace(Popen=install, run=lambda command, timeout, **kwargs: commands.append(command)))
    with pytest.raises(subprocess.TimeoutExpired):
        life.install(tmp_path)
    assert commands == [f'"{setup}" /S /D={life.home}', ["taskkill", "/F", "/T", "/PID", "123"]]
    assert waits == [1200, 10]


def test_windows_kills_distinguish_a_crash_from_end_task_and_ignore_unrelated_processes(tmp_path, monkeypatch):
    ended = []
    worker, launcher, other = [
        SimpleNamespace(pid=pid, info=dict(name=exe, cmdline=[exe, *args]), kill=lambda pid=pid: ended.append(pid))
        for pid, exe, args in [(123, "python.exe", ["-m", "jarvis"]), (456, "pythonw.exe", ["-m", "jarvis.start"]),
                               (789, "python.exe", ["live_windows_life.py", "jarvis"])]
    ]
    api = SimpleNamespace(OpenProcess=lambda flags, inherit, pid: pid, CloseHandle=lambda handle: None,
                          TerminateProcess=lambda handle, code: ended.append((handle, code)))
    processes = [worker, launcher, other]
    monkeypatch.setitem(sys.modules, "_winapi", api)
    monkeypatch.setattr(live, "require_runner", lambda: None)
    monkeypatch.setattr(live, "psutil", SimpleNamespace(process_iter=lambda fields: processes, wait_procs=lambda procs, timeout: processes.clear()))
    monkeypatch.setattr(live, "subprocess", SimpleNamespace(run=lambda command, timeout, **kwargs: ended.append(command)))
    life = live.Life(tmp_path)
    with pytest.raises(live.Failed):
        life.end(789, crash=True)
    life.end(123, crash=True)
    life.end(123, crash=False)
    life.stop()
    assert ended == [(123, 0xC0000005), ["taskkill", "/F", "/PID", "123"], 123, 456]
