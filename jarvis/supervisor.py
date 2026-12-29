"""Starts Jarvis, and changes his version when he asks for it (updates.py): `python -m jarvis` is this, with Jarvis
himself as its child.

He can't swap his own files or see that he failed to start again, so this small program does. It was loaded before
the swap, so a broken new version can't break it, and it uses nothing but Python's standard library (release.py, off.py and own_port.py too). In workspace/updates:

- request.json  what he asked for as he closed: which version, and the files with the user's own changes in them; or, after a goodbye,
                that his window stays open with a power button in it (off.py)
- state.json    what is going on, so a power cut halfway is put right at the next start; earlier versions; a bad one
- news.json     what he should say about it when he is back
- started       written by him: "started" once he is up, "left" when he was told to close, "crashed" when an error is ending him
- saved, next   the user's changed files, as they were and as they should be in the other version
- running       held by this for as long as he runs, so that opening him again shows him and doesn't start a second one
- pid           the number of the program that holds it, by which one that has hung can be ended (start.py)
- versions      in a copy from the installer, which has no git: the other versions themselves (release_updates.py)

A version counts as good once he is up and has stayed up for a bit. Otherwise everything goes back as it was.

When he stops because of an error, or is gone without a word, he is started again (`always: come_back:` in the settings), and says what was cut off
(cut_off.py). Not if he had never got up, as he would only fail again, and not for ever: after the third time in half an hour he stays closed.
- fell.json     that it happened, for him to tell
"""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import off, release

ROOT = Path(__file__).resolve().parent.parent
KEPT = "JARVIS_KEPT"            # tells Jarvis that he has this to start him again
RETURNING = "JARVIS_RETURNING"  # tells him that he has only been away for an update
kept = returning = False        # the same two, inside Jarvis (see __main__.py)
restarts = False                # and whether this one knows how to only start him again: it is the older one until he was closed after an update
rests = False                   # and whether it stays when he is shut down, to start him when his power button is pressed
fixes = False                   # and whether it can put in a fix he made for himself, and take it out (fixes.py)
FIXES = {"fix": "fixed", "unfix": "unfixed"}  # what it is asked for, and what he says of it afterwards. His version stays the same
START_SECONDS = 300             # a new version that isn't up by then won't be
SETTLE_SECONDS = 45             # and one that breaks this soon after isn't any good either
CHECK_SECONDS = 120
FELL = "JARVIS_FELL"                    # tells him that he stopped by himself, and is back
WITH_COMPUTER = "JARVIS_WITH_COMPUTER"  # tells him that nobody opened him: the computer did, as it started (with_computer.py)
fell = with_computer = False            # the same two, inside Jarvis
COME_BACK_AFTER = (2, 15, 60)           # seconds before he is started again: the first time, the second and the third
FALLS_WITHIN = 1800                     # as long as they come within so many seconds. After that it counts as the first again
CAME_BACK = "Jarvis stopped by himself"  # how the line begins between one of him and the next (start.py)
STAYS_CLOSED = "He stopped by himself"  # how the line begins that says it was once too often
# Ctrl+C, and Windows ending him as the PC shuts down; on a Mac the same, and his window closing. Nobody wants him back after those.
TOLD_TO_GO = (0xC000013A, 0x40010004, -signal.SIGINT, -signal.SIGTERM, -1, -9)  # -9: "Force Quit"
INSTALL_SECONDS = 900
KEEP = 5                        # earlier versions to go back to
SETUP = "--setup"
_held = None                    # says that he is running, as long as it is open
# These only look at something and close, so nothing is changed around them.
JUST_LOOKING = ("--check", "--route-only", "--help", "-h")


class Failed(Exception):
    """A step didn't work. The text is for the user to read."""


def folder(root: Path = ROOT) -> Path:
    return Path(root) / "workspace" / "updates"


def read(path: Path) -> dict:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def write(path: Path, data: dict):
    """All of it or nothing, even if the power goes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with open(part, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def last_line(text: str) -> str:
    lines = [x.strip() for x in (text or "").splitlines() if x.strip()]
    return lines[-1][:300] if lines else ""


class Supervisor:
    def __init__(self, argv: list[str], root: Path = ROOT, start_seconds: float = START_SECONDS,
                 settle_seconds: float = SETTLE_SECONDS, tick: float = 0.2, come_back=lambda: False, waits=COME_BACK_AFTER):
        """come_back: whether he is to be started again if he stops by himself, asked when that happens."""
        self.argv, self.root = list(argv), Path(root)
        self.start_seconds, self.settle_seconds, self.tick = start_seconds, settle_seconds, tick
        self.dir = folder(root)
        self.state_file, self.request_file = self.dir / "state.json", self.dir / "request.json"
        self.news_file, self.started_file = self.dir / "news.json", self.dir / "started"
        self.state = read(self.state_file)
        self.returning = self.fell = False
        self.come_back, self.waits, self._falls = come_back, waits, []
        self.with_computer = bool(os.environ.pop(WITH_COMPUTER, None))  # said once: started again later, he was asked for

    # ---------- running him ----------
    def run(self) -> int:
        trying = self._pick_up()
        self.request_file.unlink(missing_ok=True)  # left by a start that was cut off: nobody is waiting for it now
        while True:
            code = self._try() if trying else self._start().wait()
            trying = False
            if code is None:  # the new version is no good, and the old one is back
                self.returning = True
                continue
            job = read(self.request_file)
            self.request_file.unlink(missing_ok=True)
            self.argv = [a for a in self.argv if a != SETUP]
            if job.get("do") == "setup":  # nothing changes but that he goes through the first-run setup again
                self.argv.append(SETUP)
                continue
            if job.get("do") == "restart":  # nor here: he only reads his settings again
                self.returning = True
                continue
            if job.get("do") == "off":  # shut down, with his window still open
                print("Jarvis is off. The power button in his window starts him again. This closes with that window.")
                if not off.Off(int(job.get("port") or 0)).wait():
                    return 0
                self.returning = False  # he makes his entrance
                continue
            if not job:  # told to close, he hasn't failed, however Python itself then ended: his window may go (start.py, run_jarvis.bat)
                # End task can leave 1 (like a Python error) or -1 as an unsigned DWORD.
                # A real exception marks "crashed". Don't make the icon show a crash dialog for an intentional end.
                mark = self._marked()
                if mark == "left" or (sys.platform == "win32" and mark == "started" and code in (1, 0xFFFFFFFF)):
                    return 0
                if not self._again(code):
                    return code
                self.returning = self.fell = True
                continue
            self.returning = True
            trying = self._change(job)

    def _again(self, code: int) -> bool:
        """Whether to start him again, now that he has stopped by himself. Waits a little first: if it is the computer shutting down, this ends too."""
        mark = self._marked()
        # Ended in Task Manager he leaves a 1 too, as after an error of Python's, but then he had no time to say that it was one.
        if not code or code in TOLD_TO_GO or mark != "crashed" and (mark != "started" or code == 1) or not self.come_back():
            return False
        now = time.time()
        self._falls = [at for at in self._falls if 0 <= now - at < FALLS_WITHIN] + [now]
        times = len(self._falls)
        stays = times > len(self.waits)
        try:
            write(self.dir / "fell.json", {"at": now, "code": code, "times": times, "stayed": stays})
        except OSError as e:  # he can come back without it
            print(f"What happened couldn't be noted: {e}")
        if stays:
            print(f"\n{STAYS_CLOSED} {times} times in {FALLS_WITHIN // 60} minutes, so he stays closed now.")
            return False
        print(f"\n{CAME_BACK} (code {code}). Starting him again...")
        time.sleep(self.waits[times - 1])
        return not _shutting_down()

    def _start(self) -> subprocess.Popen:
        self.started_file.unlink(missing_ok=True)
        said = {KEPT: "4", RETURNING: self.returning, FELL: self.fell, WITH_COMPUTER: self.with_computer}
        self.fell = self.with_computer = False
        env = {**os.environ, **{k: "1" if v is True else v for k, v in said.items() if v}}
        return subprocess.Popen([sys.executable, "-m", "jarvis", *self.argv], env=env)

    def _try(self) -> int | None:
        """Run a version for the first time. His exit code, or None if it had to be undone."""
        self.state["tries"] = self.state.get("tries", 0) + 1
        self._save()
        child = self._start()
        began, up = time.monotonic(), None
        while child.poll() is None:
            now = time.monotonic()
            if up is None and self._marked():
                up = now
            if up is None and now - began > self.start_seconds:
                self._kill(child)
                return self._undo("It didn't finish starting.")
            if up is not None and now - up > self.settle_seconds:
                self._keep()
                return child.wait()
            time.sleep(self.tick)
        if self._marked() == "left":
            self._keep()
            return child.returncode
        return self._undo("It closed again straight after starting." if up or self._marked() else "It closed while starting.")

    def _marked(self) -> str:
        try:
            return self.started_file.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    @staticmethod
    def _kill(child: subprocess.Popen):
        if os.name == "nt":  # with Codex and whatever else he started
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)
        else:
            child.kill()
        child.wait()

    # ---------- changing version ----------
    def _pick_up(self) -> bool:
        """After a start that was cut off. True if a new version is still to be proven."""
        step = self.state.get("step")
        if step == "trying" and self.state.get("tries", 0) < 2:
            return True
        if step in ("switching", "trying"):
            self.returning = True
            self._undo("It was cut off halfway." if step == "switching" else "It never finished starting.")
        return False

    def _change(self, job: dict) -> bool:
        """Switch to the version he asked for. True once it is in place, still to be proven."""
        print({"back": "\nGoing back a version...", "fix": "\nPutting in a fix...", "unfix": "\nTaking out a fix..."}.get(job.get("do"), "\nUpdating Jarvis..."))
        kept = [self.dir / "saved" / str(job.get("saved")) / n for n in job.get("mine") or []]
        gone = [p.name for p in [*kept, *(self.dir / "next" / n for n in job.get("next") or [])] if not p.is_file()]
        if gone:  # nothing is changed unless it can be put back
            write(self.news_file, {"kind": "failed", "do": job.get("do"), "why": f"The copy of {gone[0]} wasn't there, so nothing was changed."})
            return False
        self.state.update(step="switching", job=job, tries=0)
        self._save()
        try:
            job["replaced"] = self._install(job.get("install") or [], job)
            self._save()
            self._put(job["to"], self.dir / "next", job.get("next") or [])
            self._put_back(job.get("packages") or [], job, "to")
            self._check()
        except Exception as e:  # anything at all: he must come back
            self._undo(str(e) if isinstance(e, Failed) else f"{e.__class__.__name__}: {e}")
            return False
        self.state["step"] = "trying"
        self._save()
        write(self.news_file, {"kind": "back" if job.get("do") == "back" else FIXES.get(job.get("do"), "updated"), "from": job["from"], "to": job["to"],
                               "says": job.get("says", ""), "card": job.get("card")})
        return True

    def _put(self, version: str, files: Path, names: list[str]):
        """Every file as it is in `version`, then the user's own on top. What git doesn't track is left alone."""
        job = self.state.get("job") or {}
        if job.get("release"):
            versions = self.dir / "versions"
            for left in (3, 2, 1, 0):
                try:
                    release.put(self.root, versions / version, [versions / str(job.get(k)) for k in ("from", "to")])
                    break
                except OSError as e:
                    if not left:
                        raise Failed(f"The files couldn't be changed: {e}") from e
                    time.sleep(1)
            for made in (self.root / "jarvis").rglob("__pycache__"):
                shutil.rmtree(made, ignore_errors=True)
            return
        git = (self.state.get("job") or {}).get("git") or "git"
        for left in (3, 2, 1, 0):  # a virus scanner or an editor may hold on to a file for a moment
            done = subprocess.run([git, "-C", str(self.root), "reset", "--hard", "--quiet", version], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace")
            if done.returncode == 0:
                break
            if not left:
                raise Failed(f"Git couldn't change the files: {last_line(done.stderr)}")
            time.sleep(1)
        # Python tells an old compiled file by its time and size, which two versions of a file can share.
        for made in (self.root / "jarvis").rglob("__pycache__"):
            shutil.rmtree(made, ignore_errors=True)
        for name in names:
            to = self.root / name
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(files / name, to)

    def _check(self):
        """Ask the new version to load everything, before it is started for real."""
        config = [x for i, x in enumerate(self.argv) if x.startswith("--config") or (i and self.argv[i - 1] == "--config")]
        try:
            done = subprocess.run([sys.executable, "-m", "jarvis", "--check", *config], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=CHECK_SECONDS, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise Failed("It didn't load in time.") from None
        if done.returncode:
            raise Failed(f"It didn't load: {last_line(done.stderr) or last_line(done.stdout)}")

    def _undo(self, why: str) -> None:
        job = self.state.get("job") or {}
        print(f"\nThat version didn't work, so I'm putting the one before back. {why}")
        news = {"kind": "failed", "do": job.get("do"), "why": why, "from": job.get("from"), "to": job.get("to")}
        try:
            self._put(job["from"], self.dir / "saved" / str(job.get("saved")), job.get("mine") or [])
            self._put_back(job.get("replaced") or [], job, "from")
        except Exception as e:  # start whatever is there: he may well work, and can say what happened
            news["stuck"] = str(e)
            print(f"That didn't go to plan either: {e}")
        if job.get("do") == "update":
            self.state["bad"] = job.get("to")
        self.state.update(step=None, job=None)
        self._save()
        write(self.news_file, news)

    def _keep(self):
        """It works, so that's his version now, and the one before is what "go back" means."""
        job = self.state.get("job") or {}
        versions = self.state.setdefault("versions", [])
        if job.get("do") == "back":
            if versions:
                versions.pop()
        elif job.get("do") not in FIXES:  # those are no versions to go back to
            # The copies of the user's files from before stay in saved; updates.py clears out those no version needs.
            versions.append({k: job.get(k) for k in ("from", "saved", "mine", "wrote", "replaced")} | ({"release": True} if job.get("release") else {}))
            self.state["bad"] = None
        self.state["versions"] = versions[-KEEP:]
        self.state.update(step=None, job=None)
        self._save()

    def _save(self):
        write(self.state_file, self.state)

    # ---------- packages ----------
    def _pip(self, *args: str) -> str:
        try:
            done = subprocess.run([sys.executable, "-m", "pip", *args, "--no-input", "--disable-pip-version-check"],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=INSTALL_SECONDS, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise Failed("Installing what it needs took too long.") from None
        if done.returncode:
            raise Failed(f"What it needs couldn't be installed: {last_line(done.stderr)}")
        return done.stdout

    def _install(self, wanted: list[str], job: dict) -> list[str]:
        """Install the packages the new version adds, by name, never the whole list: on a PC with an NVIDIA card
        that would put the processor's onnxruntime over the graphics card's. What it replaced, to put back later."""
        if not wanted:
            return []
        print(f"Installing {', '.join(wanted)}...")
        if job.get("release"):  # all of them are in its list, each with what its files must hash to
            new, listed = dict(x.split("==") for x in wanted), self._listed(job, "to")
            if missing := [x for x in wanted if "--hash=" not in listed.get(x, "")]:
                raise Failed(f"Its list doesn't say what {missing[0]} should be, so I didn't install it.")
        else:
            plan = json.loads(self._pip("install", "--dry-run", "--quiet", "--report", "-", *wanted))
            new, listed = {i["metadata"]["name"]: i["metadata"]["version"] for i in plan.get("install", [])}, {}
        have = self._installed()
        if "onnxruntime-gpu" in have:
            new = {n: v for n, v in new.items() if _plain(n) != "onnxruntime"}
        replaced = [f"{n}=={have[_plain(n)]}" for n in new if _plain(n) in have]
        job["replaced"] = replaced  # known before anything changes, in case it is cut off
        self._save()
        self._reinstall([f"{n}=={v}" for n, v in new.items()], listed)
        return replaced

    def _put_back(self, exact: list[str], job: dict, which: str):
        """What was there with the version in job[which]. By name if its list doesn't have it, as he was working with it."""
        listed = self._listed(job, which) if exact and job.get("release") else {}
        self._reinstall([x for x in exact if x in listed], listed)
        self._reinstall([x for x in exact if x not in listed])

    def _reinstall(self, exact: list[str], listed: dict | None = None):
        if exact and listed:
            path = self.dir / "packages.txt"
            path.write_text("\n".join(listed[x] for x in exact) + "\n", encoding="utf-8")
            self._pip("install", "--quiet", "--no-deps", "--only-binary", ":all:", "--require-hashes", "-r", str(path))
            path.unlink(missing_ok=True)
        elif exact:
            self._pip("install", "--quiet", "--no-deps", *exact)

    def _listed(self, job: dict, which: str) -> dict[str, str]:
        """The packages of the version in job[which] as its own list has them, hashes and all: {"numpy==2.1.0": its lines}."""
        try:
            text = (self.dir / "versions" / str(job.get(which)) / str(job.get("lock"))).read_text(encoding="utf-8")
        except OSError:
            return {}
        return {m[1]: m[0].rstrip() for m in re.finditer(r"^([A-Za-z0-9][\w.-]*==[\w.!+-]+)[^\n]*(?:\n[ \t]+[^\n]*)*", text, re.M)}

    @staticmethod
    def _installed() -> dict[str, str]:
        from importlib.metadata import distributions

        return {_plain(d.metadata["Name"]): d.version for d in distributions() if d.metadata["Name"]}


def _shutting_down() -> bool:
    if os.name != "nt":
        return False  # there this has been ended by then
    import ctypes

    return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))


def comes_back() -> bool:
    """What the settings say. Read when it is needed, as it can be changed while he runs."""
    from .config import load_config

    try:
        return bool((load_config().raw.get("always") or {}).get("come_back", True))
    except Exception:  # a typing mistake in them mustn't keep him away
        return True


def login_mark(root: Path) -> Path:
    """On a Mac: put there as the computer starts him, as nothing can be handed to what Terminal opens. In the folder for temporary files, for
    macOS keeps what starts with the computer out of Documents and the desktop, where he may live."""
    import hashlib
    import tempfile

    try:
        place = os.confstr("CS_DARWIN_USER_TEMP_DIR")
    except (ValueError, OSError, AttributeError):
        place = None
    return Path(place or tempfile.gettempdir()) / f"jarvis-with-computer-{hashlib.sha256(str(root).encode()).hexdigest()[:12]}"


def _by_the_computer(root: Path) -> bool:
    mark = login_mark(root)
    try:
        fresh = 0 <= time.time() - mark.stat().st_mtime < START_SECONDS
        mark.unlink()
        return fresh
    except OSError:
        return False


def _plain(name: str) -> str:
    return name.lower().replace("_", "-").replace(".", "-")


def pid_file(root: Path) -> Path:
    return folder(root) / "pid"


def changing(root: Path) -> bool:
    """Whether his files are being swapped for another version's."""
    return read(folder(root) / "state.json").get("step") == "switching"


def _alone(root: Path) -> bool:
    """Whether no other of him runs from this folder. Two would both answer, and write over each other's lists. The mark goes with the
    program that holds it, however that ends."""
    global _held
    locked = False
    try:
        folder(root).mkdir(parents=True, exist_ok=True)
        _held = open(folder(root) / "running", "ab")
        if os.name == "nt":
            import msvcrt

            _held.seek(0)
            msvcrt.locking(_held.fileno(), msvcrt.LK_NBLCK, 1)
            locked = True
        else:
            import fcntl

            fcntl.flock(_held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pid_file(root).write_text(str(os.getpid()))
    except OSError as e:
        if os.name == "nt":
            # The PID is just a hint for the Close button. A stale or unwritable one cannot undo a lock.
            return locked
        return e.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK)  # anything else says nothing about another
    return True


def _page(root: Path) -> tuple[str, dict | None]:
    """Where his page is, and what it says of him, or None if it isn't up."""
    from .config import load_config

    try:
        url = f"http://127.0.0.1:{int((load_config(root / 'config.yaml').raw.get('hud') or {}).get('port', 7777))}/"
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + "api/info", timeout=2) as r:
            got = json.load(r)
        return url, got if isinstance(got, dict) else None
    except urllib.error.HTTPError as e:  # shut down, and waiting for his power button (off.py)
        try:
            return url, json.load(e)
        except ValueError:
            return "", None
    except Exception:  # he may be changing version just now
        return "", None


def _ask(url: str, body: bytes = b"{}"):
    ask = urllib.request.Request(url, data=body, method="POST")
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=5).close()


def _show(url: str, setup: bool):
    """Have the one that is running bring up his window. The page of his setup has none to ask, so it is opened from here."""
    if not setup:
        return _ask(url + "api/window", b'{"do": "open"}')
    import threading

    from . import hud

    hud.open_app_window(url)
    for t in threading.enumerate():
        if t.name == "own window":
            t.join(30)


def _open_already(root: Path) -> bool:
    """His icon was clicked while he is here, or on his way: show him, rather than start another. One that is closing is waited for."""
    if _alone(root):
        return False
    if sys.platform == "win32" and os.environ.get(WITH_COMPUTER):
        return True  # a delayed Startup shortcut isn't a click, even if his power button is up
    print("Jarvis is changing version. He comes back by himself, so give him a few minutes." if changing(root) else "Jarvis is open already, or on his way...")
    began = time.monotonic()
    while True:
        busy = changing(root)
        time.sleep(2)
        if _alone(root):
            return False
        url, info = _page(root)
        if info and info.get("off"):
            try:
                _ask(url + "api/power")
                return True
            except OSError:  # it was closed, or pressed, just now
                pass
        if info and info.get("state") != "offline":
            try:
                _show(url, bool(info.get("setup")))
            except Exception as e:
                print(f"His window couldn't be opened: {e.__class__.__name__}: {e}")
            return True
        if time.monotonic() - began > START_SECONDS + (INSTALL_SECONDS if busy else 0):
            # A missing page doesn't release the Windows lock. The second icon has offered its Close button.
            return os.name == "nt"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    signal.signal(signal.SIGINT, lambda *a: None)  # Ctrl+C is for him; this closes when he does
    if any(a.split("=")[0] in JUST_LOOKING for a in argv):
        return subprocess.run([sys.executable, "-m", "jarvis", *argv], env={**os.environ, KEPT: "1"}).returncode
    trying = any(a.split("=")[0] in ("--config", "--no-hud") for a in argv)  # those are for trying things out beside him
    if not trying and sys.platform == "darwin" and _by_the_computer(ROOT):
        os.environ[WITH_COMPUTER] = "1"
    if not trying and _open_already(ROOT):
        return 0
    code = Supervisor(argv, come_back=(lambda: False) if trying else comes_back).run()
    if _held:
        _held.close()  # he is gone, though what is said below may stand there for a while
    if code and code != 0xC000013A and sys.platform == "win32" and os.environ.get("JARVIS_ICON"):  # not when Ctrl+C ended him
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, "Jarvis stopped because of an error. The black window called Jarvis in the taskbar says what it was.", "Jarvis", 0x10030)
    return code
