"""Have the real Jarvis update himself, go back, and survive a broken version, on a copy of his own.

    python tests/live_updates.py [another python.exe]

It clones this checkout into a temporary folder, with a stand-in for GitHub beside it, and types to the copy. This
Jarvis isn't touched, nothing is said aloud and no window opens. Takes a minute or two, and up to three short questions
to Claude or ChatGPT.
"""
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GITHUB = "https://github.com/AlDabbas908/jarvis-assistant"
QUIET = ("headsup", "briefing", "memory", "gaming", "game_mode", "projects", "health", "toddle", "ia")


def git(where, *args):
    done = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise SystemExit(f"git {' '.join(args)}: {done.stderr}")
    return done.stdout.strip()


class Typing:
    """A Jarvis in text mode, through all his restarts."""

    def __init__(self, python, where):
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        self.p = subprocess.Popen([python, "-m", "jarvis", "--mode", "text", "--mute", "--no-hud"], cwd=where, env=env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.got: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: [self.got.put(b) for b in iter(lambda: self.p.stdout.read(1), b"")] + [self.got.put(None)], daemon=True).start()

    def until_asked(self, seconds=240):
        """Everything printed until he waits for the next request."""
        out, until = b"", time.time() + seconds
        while time.time() < until:
            try:
                b = self.got.get(timeout=1)
            except queue.Empty:
                continue
            if b is None:
                break
            out += b
            if out.endswith(b"You: "):
                break
        said = out.decode("utf-8", "replace").replace("\r", "")
        print("   | " + said.strip().replace("\n", "\n   | "), flush=True)
        return said

    def type(self, text, **kw):
        print(f"\n>>> {text}", flush=True)
        self.p.stdin.write(text.encode() + b"\n")
        self.p.stdin.flush()
        return self.until_asked(**kw)


def main(python=sys.executable):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    failed = []

    def expect(what, ok):
        print(f"   {'ok  ' if ok else 'FAIL'} {what}", flush=True)
        if not ok:
            failed.append(what)

    tmp = Path(tempfile.mkdtemp(prefix="jarvis-updates-"))
    hub, pc = tmp / "hub", tmp / "pc"
    git(tmp, "clone", "-q", "--no-hardlinks", str(ROOT), str(hub))
    git(hub, "checkout", "-q", "-B", "main")
    git(hub, "config", "user.name", "Test")
    git(hub, "config", "user.email", "test@example.com")
    git(tmp, "clone", "-q", "-b", "main", str(hub), str(pc))
    git(pc, "config", f"url.{hub.as_uri()}.insteadOf", GITHUB)
    first = git(pc, "rev-parse", "HEAD")

    def release(title, change, text):
        path = hub / change
        path.write_text(text(path.read_text(encoding="utf-8")), encoding="utf-8")
        git(hub, "commit", "-q", "-am", title)

    config = pc / "config.yaml"  # his own settings
    text = config.read_text(encoding="utf-8")
    for section in QUIET:
        text = re.sub(rf"(?m)^({section}:.*\n(?:[ #].*\n)*?  enabled: )true", r"\1false", text)
    text = re.sub(r"(?m)^(  humour: )[\d.]+", r"\g<1>0.05", text)
    config.write_text(text, encoding="utf-8")
    before = config.read_bytes()
    (pc / "notes.md").write_text("- Ms Haddad - Chemistry\n", encoding="utf-8")

    began = time.time()
    j = Typing(python, pc)
    j.until_asked()
    print(f"   (up after {time.time() - began:.0f}s)")
    expect("nothing new at first", "up to date" in j.type("is there an update?"))
    release("Keep a shopping list by voice", "config.yaml", lambda t: t + "\nshopping:\n  enabled: true\n")
    said = j.type("is there an update?")
    expect("offered, not done", "Shall I update?" in said and git(pc, "rev-parse", "HEAD") == first)
    j.type("no")
    began = time.time()
    said = j.type("update yourself")
    print(f"   (away for {time.time() - began:.0f}s)")
    expect("updated and said so", "The update went well" in said and git(pc, "rev-parse", "HEAD") == git(hub, "rev-parse", "HEAD"))
    now = config.read_text(encoding="utf-8")
    expect("his settings and the new ones", "humour: 0.05" in now and "shopping:" in now)
    expect("his notes", "Ms Haddad" in (pc / "notes.md").read_text(encoding="utf-8"))
    expect("what's new", "on the version from" in j.type("what's new in this version?"))
    said = j.type("go back to the last version")
    expect("back, to the letter", "back on the earlier version" in said and git(pc, "rev-parse", "HEAD") == first and config.read_bytes() == before)
    release("Greet the user", "jarvis/main.py", lambda t: t.replace("    _back_again(brain, speaker, bus)\n    print(\"Type", "    raise RuntimeError('broken on purpose')\n    print(\"Type"))
    said = j.type("update yourself")
    expect("a version that won't start is undone", "put this one back" in said and "broken on purpose" in said)
    expect("and nothing is lost", git(pc, "rev-parse", "HEAD") == first and config.read_bytes() == before)
    expect("he works", "wouldn't start here" in j.type("is there an update?"))
    j.type("goodbye")
    expect("closed for good", j.p.wait(30) == 0)
    print(f"\n{'All good.' if not failed else 'FAILED: ' + '; '.join(failed)}  ({tmp})")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
