"""On a fresh GitHub-hosted windows-latest runner, from this checkout:

    python -m pip install psutil pywin32
    python tests/live_windows_life.py dist

Use a separate 64-bit Python 3.12, dist/Jarvis-Setup.exe built from this revision, no classic Outlook or
existing installation, internet for the installer, 5 GB free and about 25 minutes including downloads.
This ends ALL running Jarvis processes. Never run it on a personal PC or a self-hosted runner.

Only the disposable installation gets a stand-in entry point. The shortcut, launcher, supervisor, lock,
typed answer and recovery are real. No sign-in, microphone, speaker, paid model or desktop input.
"""
import os
import sys


def require_runner():
    if not (sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"):
        sys.exit("REFUSED: only for a GitHub-hosted Windows Actions runner. This ends every running Jarvis.")


if __name__ == "__main__":
    require_runner()  # before importing dependencies, looking at paths, creating files or finding processes

import json
import shutil
import socket
import subprocess
import tempfile
import time
from contextlib import ExitStack, suppress
from pathlib import Path

import psutil

from stand_ins.windows_life import QUESTION

SILENT = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
STAND_IN = Path(__file__).parent / "stand_ins/windows_life.py"
USER = "Zoé Lúne"
CRASH = 0xC0000005  # a Windows access violation, quite different from End task
REGISTRATION = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"


class Failed(Exception):
    """Only fixed descriptions go in the job log. Never include a child process's text or an exception's arguments."""


def check(ok, reason):
    if not ok:
        raise Failed(reason)


def until(what, test, seconds=45):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := test():
            return result
        time.sleep(0.1)
    raise Failed(f"timed out waiting for {what} ({seconds}s)")


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def running():
    require_runner()
    for p in psutil.process_iter(["name", "cmdline"]):
        cmd = p.info["cmdline"] or []
        if (p.info["name"] or "").lower() in ("python.exe", "pythonw.exe") and cmd[1:3] in (["-m", "jarvis"], ["-m", "jarvis.start"]):
            yield p


def stop_all():
    require_runner()
    for _ in range(3):  # a supervisor could have been in the middle of a restart
        processes = list(running())
        if not processes:
            return
        for p in processes:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(processes, timeout=5)
    check(not list(running()), "a Jarvis process survived cleanup")


class Life:
    delays = (2, 15, 60)

    def __init__(self, folder):
        self.home = folder / USER / "Jarvis"
        self.python = self.home / ".venv/Scripts/python.exe"
        self.quiet = self.python.with_name("pythonw.exe")
        self.control = self.home / "control"
        self.updates = self.home / "workspace/updates"
        self.report = self.home / "logs/why-he-stopped.txt"
        self.env = {**os.environ, "PYTHONUTF8": "1", "USERPROFILE": str(self.home.parent), "HOME": str(self.home.parent)}
        for key in ("PYTHONPATH", "PYTHONHOME", "JARVIS_KEPT", "JARVIS_FELL", "JARVIS_RETURNING", "JARVIS_WITH_COMPUTER", "JARVIS_ICON"):
            self.env.pop(key, None)

    def run(self, code):
        return subprocess.run([str(self.python), "-c", code], cwd=self.home, env=self.env, timeout=60, **SILENT).returncode

    def install(self, dist):
        require_runner()
        setup = dist / "Jarvis-Setup.exe"
        check(setup.is_file(), "missing Jarvis-Setup.exe")
        self.home.parent.mkdir()
        # NSIS requires /D last and unquoted, even for spaces.
        setup_process = subprocess.Popen(f'"{setup}" /S /D={self.home}', **SILENT)
        try:
            check(setup_process.wait(timeout=1200) == 0, "the silent installer failed")
        finally:
            if setup_process.poll() is None:  # include any download still holding the temporary directory
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(setup_process.pid)], timeout=15, **SILENT)
                setup_process.wait(timeout=10)
        check(self.python.is_file() and self.quiet.is_file(), "the installed Python is missing")
        check(self.run("from pathlib import Path; from jarvis.release import whole; raise SystemExit(not whole(Path.cwd()))") == 0,
              "installed files differ from the release manifest")

    def prepare(self):
        self.control.mkdir()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        settings = {"hud": {"port": port, "enabled": True}, "voice": {"input_mode": "wakeword"}, "always": {"come_back": True}}
        (self.home / "settings.yaml").write_text(json.dumps(settings), encoding="utf-8")
        shutil.copyfile(STAND_IN, self.home / "life.py")
        with (self.home / "jarvis/main.py").open("a", encoding="utf-8") as f:
            f.write("\nfrom life import main\n")  # keep the installed respond(), replace only its outer loop

    def launch(self, command, cwd):
        return subprocess.Popen(command, cwd=cwd, env=self.env, **SILENT)

    def start(self, shortcut=False):
        if shortcut:
            check(self.run("import life; life.startup(True)") == 0, "could not create or read the Startup link")
            target, args, cwd = read(self.control / "shortcut")
            check(Path(target) == self.quiet and Path(cwd) == self.home and args == "-m jarvis.start --with-computer",
                  "wrong Startup executable, arguments or working directory")
            self.launcher = self.launch(f'"{target}" {args}', cwd)
        else:
            self.launcher = self.launch([str(self.quiet), "-m", "jarvis.start"], self.home)
        return self.ready()

    def ready(self, seconds=45):
        def new():
            check(self.launcher.poll() is None, "the launcher closed before Jarvis was ready")
            for path in self.control.glob("up-*.json"):
                if path not in self.seen and (up := read(path)):
                    self.seen.add(path)
                    return up
        return until("a new child to answer", new, seconds)

    def end(self, pid, crash):
        require_runner()
        check(any(p.pid == pid for p in running()), "the answering Jarvis is no longer running")
        if crash:
            import _winapi
            handle = _winapi.OpenProcess(1, False, pid)  # PROCESS_TERMINATE, only the worker, never its supervisor
            try:
                _winapi.TerminateProcess(handle, CRASH)
            finally:
                _winapi.CloseHandle(handle)
        else:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)], timeout=15, check=True, **SILENT)

    def closed(self):
        until("the launcher to close", lambda: self.report.exists() or self.launcher.poll() is not None, 20)
        check(not self.report.exists() and not (self.updates / "fell.json").exists(), "an intentional end was reported as a crash")
        check(self.launcher.returncode == 0, "the launcher reported an error")
        until("all Jarvis processes to exit", lambda: not self.instances(), 10)
        check(len(self.seen) == len(list(self.control.glob("up-*.json"))), "an extra child started")

    def goodbye(self):
        (self.control / "bye").touch()
        self.closed()

    def startup(self):
        check(self.start(shortcut=True)["login"], "the child did not know the computer started it")
        self.goodbye()
        check(self.run("import life; life.startup(False)") == 0, "Startup shortcut could not be removed")
        return "the saved command started quietly and the shortcut was removed"

    def interrupted(self):
        child = self.start()
        (self.control / "ask").touch()
        until("the model to start answering", (self.control / "answering").exists)
        doing = self.home / "workspace/.jarvis_doing.json"
        check(read(doing).get("now", {}).get("text") == QUESTION, "the unfinished request was not recorded")
        self.end(child["pid"], crash=True)
        back = self.ready()
        check(back["pid"] != child["pid"] and back["fell"] and back["recovered"] and not doing.exists(),
              "the new child did not report and clear the interrupted answer")
        self.goodbye()
        return "a new child remembered the request and offered a retry"

    def four(self):
        before = time.monotonic()
        child = self.start()
        for n, delay in enumerate((*self.delays, None), 1):
            at = time.monotonic()
            self.end(child["pid"], crash=True)
            if delay is not None:
                child = self.ready(delay + 45)
                check(time.monotonic() - at >= delay, "the restart delay was too short")
                check(child["fell"] and child["news"]["times"] == n and not child["news"]["stayed"], "wrong restart count")
        check(time.monotonic() - before < 1800, "the crashes were more than 30 minutes apart")
        until("the fourth crash report", lambda: self.report.exists() and self.report.stat().st_size)
        note = read(self.updates / "fell.json")
        check(note.get("times") == 4 and note.get("stayed") and "stays closed" in self.report.read_text(encoding="utf-8"),
              "the fourth crash did not explain why he stayed closed")
        check(len(list(self.control.glob("up-*.json"))) == 4, "unexpected number of starts")
        self.stop()  # the launcher is showing the error, with nobody there to dismiss it
        self.report.unlink()
        again = self.start()
        check(not again["fell"] and again["news"] == note and again["stayed"], "manual start lost the fourth crash")
        self.goodbye()
        return "three restarts, then stayed closed with a reason until reopened"

    def task_manager(self):
        self.end(self.start()["pid"], crash=False)
        self.closed()
        return "End task left him closed without an error or restart"

    def twice(self):
        child = self.start()
        first = (self.updates / "pid").read_text()
        original = self.instances()
        self.click()
        until("the existing window to be requested", (self.control / "shown").exists)
        until("the second launcher to leave only the first instance", lambda: self.instances() == original, 15)
        check((self.updates / "pid").read_text() == first and psutil.pid_exists(child["pid"]), "the original instance was replaced")
        self.goodbye()
        return "the second icon click showed the original child"

    def click(self):
        subprocess.run(["cmd.exe", "/d", "/c", "run_jarvis.bat"], cwd=self.home, env=self.env, check=True, timeout=20, **SILENT)

    def accents(self):
        check(self.start()["profile"], "the profile or working directory changed")
        self.goodbye()
        return "the installed interpreter ran under the accented profile with spaces"

    def stale(self):
        self.start()
        old = (self.updates / "pid").read_text()
        self.stop()
        check((self.updates / "running").exists(), "the forced stop left no lock file to test")
        self.start()
        check((self.updates / "pid").read_text() != old, "the new supervisor did not claim the lock")
        self.goodbye()
        return "the lock was reclaimed after forced termination"

    def email(self):
        code = self.run("import life; life.email()")
        check(code == 0, {2: "runner has classic Outlook", 3: "web mail was not selected", 4: "test inbox was not read",
                          5: "missing classic Outlook was not explained"}.get(code, "email probe failed"))
        return "read a stand-in web inbox and explained missing Outlook without Chrome"

    def stop(self):
        stop_all()

    def instances(self):
        return {p.pid for p in running()}

    def reset(self):
        self.stop()
        self.seen = set()
        for path in self.control.iterdir():
            path.unlink()
        for path in (self.report, self.updates / "fell.json", self.home / "workspace/.jarvis_doing.json"):
            path.unlink(missing_ok=True)


def report(name, test):
    try:
        reason = test()
    except Failed as e:
        print(f"FAIL {name} - {e}", flush=True)
    except Exception as e:
        print(f"FAIL {name} - {type(e).__name__}", flush=True)
    else:
        print(f"PASS {name} - {reason}", flush=True)
        return True
    return False


def checks(life, dist):
    def install():
        life.install(dist)
        life.prepare()
        return "verified the release in a private folder"

    installed = report("install", install)
    passed = installed
    for name, test in [("Startup shortcut", life.startup), ("mid-answer crash", life.interrupted), ("four crashes", life.four),
                       ("Task Manager", life.task_manager), ("two starts", life.twice), ("accents and spaces", life.accents),
                       ("stale lock", life.stale), ("no Outlook", life.email)]:
        def one():
            check(installed, "installation failed")
            life.reset()
            return test()
        passed = report(name, one) and passed
    return passed


def windows(dist):
    require_runner()
    import winreg
    from win32com.shell import shell, shellcon

    links = [Path(shell.SHGetFolderPath(0, where, None, 0)) / "Jarvis.lnk" for where in
             (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_PROGRAMS, shellcon.CSIDL_STARTUP)]
    check(not any(p.exists() for p in links), "runner already has Jarvis shortcuts")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REGISTRATION):
            raise Failed("runner already has Jarvis installed")
    except FileNotFoundError:
        pass
    with suppress(FileNotFoundError):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as key:
            winreg.QueryValueEx(key, "Jarvis.lnk")
            raise Failed("runner already has a Startup setting for Jarvis")

    def unregister():
        # Don't run removal's account cleanup. Only remove this test's registration and Startup setting.
        with suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REGISTRATION)
        with suppress(FileNotFoundError):
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, "Jarvis.lnk")

    with tempfile.TemporaryDirectory(prefix="life-") as folder, ExitStack() as cleanup:
        cleanup.callback(unregister)
        for link in links:
            cleanup.callback(link.unlink, missing_ok=True)
        cleanup.callback(stop_all)
        stop_all()
        return checks(Life(Path(folder)), dist)


def main():
    require_runner()
    try:
        return 0 if windows(Path(sys.argv[1] if sys.argv[1:] else "dist").resolve()) else 1
    except Failed as e:
        print(f"FAIL runner - {e}")
    except Exception as e:
        print(f"FAIL setup or cleanup - {type(e).__name__}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
