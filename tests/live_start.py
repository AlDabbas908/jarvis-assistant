"""Really start Jarvis, talk to him and close him, to find out what tests of the parts don't: whether he runs at all.

    python tests/live_start.py [--typed] [--voices FOLDER] [--whisper tiny.en] [--from FOLDER]

GitHub runs this on Windows for every change (.github/workflows/check.yml), and it works on any computer. It starts a
copy of this checkout in a temporary folder, with nobody signed in to anything: stand-ins answer for Codex and Claude,
the microphone and the speaker. All the rest is real, the wake word, speech recognition and voice included. First he is
typed to, then "Hey Jarvis, what's the time?" is said to him in his own voice. This Jarvis isn't touched, nothing is
said aloud and no window opens. On Windows he is then started once more as his icon does it, with no window for his text
(jarvis/start.py); only the small one that says he is on his way may show for a moment. Takes a minute or two.

--typed     leave the voice half out (it downloads the models if they aren't there)
--from      start the Jarvis in another folder instead, such as an installed one (then run this with that one's Python)
"""
import argparse
import hashlib
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
STAND_INS = Path(__file__).resolve().parent / "stand_ins"
# What shows that something broke, though he may have carried on without it.
BROKEN = re.compile(r"^Traceback \(most recent call last\)|^Exception (?:in|ignored)|^\[error\]|^HUD couldn't start|voice unavailable|"
                    r"^No text-to-speech|That version didn't work|app server unavailable", re.M)
CLOCK = re.compile(r"\d{1,2}[:.]\d\d|o'clock")
START_SECONDS = 240
VOICE = "kokoro-v1.0.onnx"  # the one for graphics cards. On a small computer the "quick" int8 one takes half a minute a sentence


class Broken(Exception):
    pass


def copy_of(source: Path, to: Path) -> Path:
    """The files git knows, as they are now: no notes, logs or settings of anyone's workspace. Of an installed copy, the files it came with."""
    if not (source / ".git").exists() and (source / "release.json").is_file():
        names = "\0".join([*json.loads((source / "release.json").read_text(encoding="utf-8"))["files"], "release.json"])
        (to / "workspace").mkdir(parents=True)
        (to / "workspace/setup.json").write_text('{"done": "2026-01-01T00:00:00"}', encoding="utf-8")  # or he would open his setup first
    else:
        names = subprocess.run(["git", "-C", str(source), "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8")
    for name in filter(None, names.split("\0")):
        if (source / name).is_file():
            (to / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, to / name)
    return to


def stand_in(folder: Path, name: str) -> str:
    """A command that runs stand_ins/<name>.py, for the settings."""
    script = STAND_INS / f"{name}.py"
    if sys.platform == "win32":
        at = folder / f"{name}.cmd"
        at.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    else:
        at = folder / name
        at.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        at.chmod(0o755)
    return str(at)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def settings(jarvis: Path, tmp: Path, voices: Path, whisper: str) -> tuple[Path, int]:
    """His own config.yaml, pointed at the stand-ins, with what is off until it's filled in filled in."""
    cfg = yaml.safe_load((jarvis / "config.yaml").read_text(encoding="utf-8"))
    notes = tmp / "notes"
    notes.mkdir()
    (notes / "Gas exchange.md").write_text("# Gas exchange\n\nAlveoli have thin walls, so oxygen diffuses quickly.\n", encoding="utf-8")
    port = free_port()
    for section, more in {
        "codex": {"command": stand_in(tmp, "codex")}, "claude": {"command": stand_in(tmp, "claude")},
        "hud": {"port": port, "open_window": False, "city": "Amman"}, "headsup": {"events": False},  # he would start the real Outlook for those
        "voice": {"whisper_model": whisper, "voices_dir": str(voices), "kokoro_model": VOICE},
        "quiz": {"notes_folder": str(notes)}, "vaults": {"folders": [str(notes)]}, "debug_log": {"folder": str(tmp / "logs")},
    }.items():
        cfg[section] = {**(cfg.get(section) or {}), **more}
    cfg["arabic"]["enabled"] = False  # 400 MB to download
    cfg["user_real_name"] = "Mohammed"
    at = tmp / "config.yaml"
    at.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return at, port


class Running:
    """`python -m jarvis`, the way the shortcut starts him, with everything he prints."""

    ICON = [str(Path(sys.executable).with_name("pythonw.exe")), "-m", "jarvis.start"]

    def __init__(self, jarvis: Path, tmp: Path, config: Path, port: int, *args: str, also: list[str] = (), icon: bool = False):
        self.tmp, self.port, self.out = tmp, port, ""
        self.says = tmp / "says"
        self.says.mkdir(exist_ok=True)
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "JARVIS_CHECK_SAYS": str(self.says),
               "PYTHONPATH": os.pathsep.join([str(STAND_INS / "sound"), *also])}
        self.seen = len(self.log())
        self.jarvis, self.env = jarvis, env
        if icon:  # it takes no settings but those in his folder
            shutil.copyfile(config, jarvis / "config.yaml")
        self.p = subprocess.Popen(self.ICON if icon else [sys.executable, "-m", "jarvis", "--config", str(config), *args], cwd=jarvis, env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self._got: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for b in iter(lambda: self.p.stdout.read1(4096), b""):
            self._got.put(b)
        self._got.put(None)

    def _take(self):
        while True:
            try:
                b = self._got.get_nowait()
            except queue.Empty:
                return
            if b:
                new = b.decode("utf-8", "replace").replace("\r", "")
                self.out += new
                print(new, end="", flush=True)

    def log(self) -> list[dict]:
        """What he wrote in his debug log."""
        return [json.loads(x) for f in sorted((self.tmp / "logs").glob("*.jsonl")) for x in f.read_text(encoding="utf-8").splitlines()]

    def until(self, what: str, true, seconds: float):
        """Wait for something to be true. He must be running until then, and nothing may break."""
        end = time.time() + seconds
        while True:
            closed = self.p.poll() is not None
            self._take()
            found = true()
            if found:
                return found
            if closed:
                raise Broken(f"he closed (code {self.p.returncode}) before {what}")
            if time.time() > end:
                raise Broken(f"after {seconds:.0f} seconds, still not {what}")
            time.sleep(0.1)

    def ask(self, text: str, right, seconds: float = 60) -> str:
        """Type something on his screen, and wait for an answer that is right."""
        print(f"\n>>> {text}", flush=True)
        body = json.dumps({"text": text}).encode()
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/api/ask", body, {"Content-Type": "application/json"}), timeout=10).close()
        return self.answered(text, right, seconds)

    def answered(self, text: str, right, seconds: float) -> str:
        entry = self.until(f"an answer to {text!r}", lambda: next((e for e in self.log()[self.seen:] if e["event"] == "exchange"), None), seconds)
        self.seen = self.log().index(entry) + 1
        if not right(entry):
            raise Broken(f"the wrong answer to {text!r}: {entry.get('reply') or entry.get('error')!r}")
        return entry["reply"]

    def page(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=10) as r:
            if b"<html" not in r.read().lower():
                raise Broken("his screen's page is empty")

    def post(self, path: str, **what):
        body = json.dumps(what).encode()
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", body, {"Content-Type": "application/json"}), timeout=10).close()

    def state(self) -> str:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/info", timeout=5) as r:
                return json.load(r)["state"]
        except urllib.error.HTTPError as e:
            return "off" if e.code == 503 else ""
        except (OSError, ValueError):
            return ""

    def up(self) -> bool:
        return self.state() not in ("", "off", "offline")

    def off_and_on(self, icon: bool = False):
        """Shut down with his window open, he leaves a power button in it (jarvis/off.py), which starts him again. So does his icon."""
        def page():  # his window: it looks for him again whenever it loses him
            while not shut.is_set():
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/events", timeout=20) as r:
                        while r.readline() and not shut.is_set():
                            pass
                except OSError:
                    pass
                time.sleep(0.5)

        shut = threading.Event()
        threading.Thread(target=page, daemon=True).start()
        time.sleep(1)
        print("\n>>> goodbye, with his window open", flush=True)
        self.post("/api/ask", text="goodbye")
        self.until("off, with his power button there", lambda: self.state() == "off", 40)
        before = self.out.count("You: ")
        if icon:
            print(">>> his icon", flush=True)
            subprocess.run(self.ICON, cwd=self.jarvis, env=self.env, check=True, timeout=60)
        else:
            self.post("/api/power")
        self.until("on again", lambda: self.up() and (icon or self.out.count("You: ") > before), START_SECONDS)
        shut.set()

    def goodbye(self):
        print("\n>>> goodbye", flush=True)
        self.post("/api/ask", text="goodbye")
        try:
            code = self.p.wait(40)
        except subprocess.TimeoutExpired:
            raise Broken("he didn't close when told goodbye") from None
        time.sleep(0.3)
        self._take()
        if code:
            raise Broken(f"he closed with an error (code {code})")

    def sound(self):
        """Nothing broke on the way, in what he printed or in his log."""
        self._take()
        bad = BROKEN.search(self.out)
        if bad:
            raise Broken(f"something broke: {self.out[bad.start():].strip()[-1500:]}")
        wrong = next((e for e in self.log() if e["event"] in ("crash", "startup_failed") or e.get("traceback")), None)
        if wrong:
            raise Broken(f"his log has an error: {wrong.get('traceback') or wrong.get('error')}")

    def kill(self):
        if self.p.poll() is None:
            if sys.platform == "win32":  # with the Jarvis that the supervisor started
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.p.pid)], capture_output=True)
            else:
                subprocess.run(["pkill", "-P", str(self.p.pid)])
                self.p.kill()


def the_time(entry: dict) -> bool:
    return bool(CLOCK.search(entry.get("reply") or ""))


def typed(run: Running):
    run.until("ready", lambda: "You: " in run.out, START_SECONDS)
    run.page()
    run.ask("what's the time?", the_time)
    run.ask("what can you do?", lambda e: e.get("reply"))
    run.ask("tell me something nice about the sea", lambda e: "Good evening" in (e.get("reply") or ""))  # all the stand-in says
    run.ask("yeah, alright, go ultron mode", lambda e: e.get("to") == "ultron")
    run.ask("switch back", lambda e: e.get("to") == "jarvis")
    run.ask("remind me to stretch in 2 seconds", lambda e: "stretch" in (e.get("reply") or ""))
    run.until("the reminder", lambda: re.search(r"stretch", run.out.split("in 2 seconds")[-1]), 30)
    time.sleep(8)  # what looks at things in the background has had a turn
    run.sound()
    run.off_and_on()
    run.ask("what's the time?", the_time)
    run.goodbye()
    run.sound()


def by_icon(run: Running):
    """With no window for his text, all there is to see of him is his page and his log."""
    run.until("on his page", run.up, START_SECONDS)
    run.ask("what's the time?", the_time)
    run.off_and_on(icon=True)
    run.ask("what's the time?", the_time)
    run.goodbye()
    run.sound()
    if (run.tmp / "logs/why-he-stopped.txt").exists():
        raise Broken("he said that he stopped because of an error")


def muted(run: Running, clip: Path):
    """With his microphone muted by asking he hears nothing, and "unmute" typed brings him back. Muted himself, he makes no sound."""
    run.ask("mute your microphone", lambda e: "Unmute mic" in (e.get("reply") or ""))
    time.sleep(8)  # until he has said so
    shutil.copyfile(clip, run.says / "muted.part")
    os.replace(run.says / "muted.part", run.says / "muted.pcm")
    time.sleep(12)
    if any(e["event"] in ("heard", "exchange") for e in run.log()[run.seen:]):
        raise Broken("he heard something with his microphone muted")
    run.ask("unmute", lambda e: "hear you again" in (e.get("reply") or ""))
    time.sleep(5)
    shutil.copyfile(clip, run.says / "back.part")
    os.replace(run.says / "back.part", run.says / "back.pcm")
    run.answered("the time, asked aloud after unmuting", the_time, 45)
    time.sleep(5)
    run.ask("mute yourself", lambda e: "voice is off" in (e.get("reply") or ""))
    (run.says / "out.played").unlink(missing_ok=True)
    run.ask("what's the time?", the_time)
    time.sleep(4)
    if (run.says / "out.played").exists():
        raise Broken("he spoke with his voice muted")
    run.ask("unmute yourself", lambda e: "I'm back" in (e.get("reply") or ""))


def spoken(run: Running, clip: Path):
    run.until("listening", lambda: re.search(r'Listening for "(?:Hey )?Jarvis"', run.out), START_SECONDS)
    run.page()
    time.sleep(3)  # until "All systems ready" is over
    for n in range(3):
        print('\n>>> (aloud) "Hey Jarvis, what\'s the time?"', flush=True)
        shutil.copyfile(clip, run.says / f"{n}.part")
        os.replace(run.says / f"{n}.part", run.says / f"{n}.pcm")
        try:
            said = run.answered("the time, asked aloud", the_time, 45)
            break
        except Broken:
            if n == 2 or run.p.poll() is not None:
                raise
    if "played" not in {f.suffix[1:] for f in run.says.iterdir()}:
        raise Broken(f"he answered ({said}) but nothing came out of the speaker")
    muted(run, clip)
    run.sound()
    run.goodbye()
    run.sound()


MAKE_CLIP = """
import sys
from pathlib import Path
import numpy as np
from jarvis.voice_out import KokoroSpeaker
s = KokoroSpeaker(model=sys.argv[3], voices_dir=Path(sys.argv[1]), device="cpu", speed=1.0)
heard = np.concatenate([s.synth("Hey Jarvis!"), np.zeros(2400, dtype=np.float32), s.synth("What's the time?")])
at = np.arange(0, len(heard), 24000 / 16000)
(np.interp(at, np.arange(len(heard)), heard) * 26000).astype("<i2").tofile(sys.argv[2])
"""


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--typed", action="store_true")
    p.add_argument("--voices", type=Path)
    p.add_argument("--whisper", default="tiny.en")
    p.add_argument("--from", dest="source", type=Path, default=ROOT)
    args = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.voices:
        args.voices.mkdir(parents=True, exist_ok=True)
    runs = [("typed", typed, ("--mode", "text", "--mute"))]
    if not args.typed:
        runs.append(("spoken", spoken, ("--mode", "wakeword")))
        if sys.platform == "win32":
            runs.append(("icon", by_icon, ()))
    for name, talk, how in runs:
        tmp = Path(tempfile.mkdtemp(prefix=f"jarvis-start-{name}-"))
        jarvis = copy_of(args.source.resolve(), tmp / "jarvis")
        config, port = settings(jarvis, tmp, (args.voices or tmp / "voices").resolve(), args.whisper)
        print(f"\n===== {name} =====", flush=True)
        run = None
        try:
            voices = (args.voices or tmp / "voices").resolve()
            clip = voices / f"hey-{hashlib.sha256(MAKE_CLIP.encode()).hexdigest()[:8]}.pcm"  # kept with the models
            if talk is spoken and not clip.exists():
                subprocess.run([sys.executable, "-c", MAKE_CLIP, str(voices), str(clip), VOICE], cwd=jarvis, check=True)
            began = time.time()
            run = Running(jarvis, tmp, config, port, *how, icon=talk is by_icon)
            talk(run, *([clip] if talk is spoken else []))
        except (Broken, OSError, subprocess.CalledProcessError) as e:
            print(f"\n\nFAILED ({name}): {e}\n({tmp})", flush=True)
            return 1
        finally:
            if run:
                run.kill()
        print(f"\nHe started, answered and closed ({name}, {time.time() - began:.0f}s).", flush=True)
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
