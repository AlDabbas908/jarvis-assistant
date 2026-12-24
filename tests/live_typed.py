"""Really start Jarvis and type a request for each of his newer features at him, to see what he says on this kind of computer.

    python tests/live_typed.py [a word ...]     only the requests with one of these words in them

Like live_start.py it runs a copy of this checkout with stand-ins for Codex and Claude, no microphone, no sound and no window. His home
folder is a made-up one too, so no real files are looked at. On a Mac every other app is out of reach (osascript says at once that it isn't
allowed), so macOS has nothing to ask. Email, the calendar and what is copied are off for the same reason. About a minute.
"""
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import live_start as start

MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
# (what is typed, what his answer has to have in it, and on a Mac if that is something else)
ASKED = (
    ("what's the time?", r"\d:\d\d"),
    ("what did he just say?", "Shall I keep the last minute", "can't do that on a Mac.*Windows PC I can"),
    ("catch what I miss", "", "can't do that on a Mac"),
    ("be my wallpaper", "", "only be the wallpaper on Windows"),
    ("show me the lyrics", "Nothing is playing"),
    ("show me how a jet engine works", "turbofan"),
    ("take it apart", "There"),
    ("what does the turbine do?", "spins the turbine"),
    ("close it", "Gone"),
    ("how far is London from Dubai?", "5,500 kilometres"),
    ("go back to yourself", "Myself again"),
    ("show me tonight's sky", "Here's the sky"),
    ("where is Jupiter tonight?", "Jupiter"),
    ("close the sky", "Gone"),
    ("join my last two PDFs", "in one PDF of 2 pages"),
    ("undo that", "Undone"),
    ("clean up my downloads", "Move those files into folders in Downloads"),
    ("yes", "", "(?i)moved|done"),
    ("undo that", "(?i)back|undone"),
    ("where did my day go?", "."),
    ("wake me up like Tony Stark at 7", "I'll wake you at 7 AM"),
    ("play me at chess", "you begin"),
    ("e4", "."),
    ("stop the game", "keep the board"),
    ("party mode", "Party mode on", "can't hear Spotify alone on this Mac"),
    ("stop the party", "Party mode off"),
    ("record my screen", "", "can't record the screen on a Mac"),
    ("clip that", "", "Windows PC"),
    ("what are you working on?", "."),
    ("welcome me back", "when there's news"),
    ("stop welcoming me back", "won't welcome you back"),
    ("stand up", "On my feet"),
    ("sit down", "usual self"),
    ("how many words is this?", "", "Accessibility|Command A"),
    ("cite this page", "", "."),
    ("what do I need in my bag tomorrow?", "bag"),
    ("can I show you a photo?", "phone"),
    ("turn off my lights", "", "can't work any lights from this Mac"),
    ("make my lights blue", "", "can't work any lights from this Mac"),
    ("hey Friday", "."),
    ("switch back", "."),
    ("what can you do on this computer?", "", "this Mac"),
    ("what can you do with the wallpaper?", "."),
    ("how do I remove you?", "folder"),
)
NOT_ALLOWED = """#!/bin/sh
case "$*" in *"tell app"*|*'application "'*) printf '%%s\\n\\n' "$*" >> "%s"
echo "execution error: Not authorized to send Apple events to that app. (-1743)" >&2; exit 1;; esac
exec /usr/bin/osascript "$@"
"""


def made_up_home(tmp: Path) -> Path:
    from PIL import Image

    home = tmp / "home"
    for name in ("Downloads", "Documents", "Desktop", "Pictures", "Movies", "Music"):
        (home / name).mkdir(parents=True)
    for n in (1, 2):
        Image.new("RGB", (600, 800), (40 * n, 90, 120)).save(home / "Downloads" / f"scan {n}.pdf")
    Image.new("RGB", (600, 800)).save(home / "Downloads/IMG_1.jpg")
    long_ago = time.time() - 90 * 86400
    for name in ("Setup.dmg", "old notes.txt"):
        (home / "Downloads" / name).write_bytes(name.encode() * 100)
    for file in (home / "Downloads").iterdir():
        os.utime(file, (long_ago, long_ago))
    return home


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    words = [w.lower() for w in sys.argv[1:]]
    tmp = Path(tempfile.mkdtemp(prefix="jarvis-typed-")).resolve()
    home, tools, apps = made_up_home(tmp), tmp / "bin", tmp / "apps.txt"
    tools.mkdir()
    if MAC:
        (tools / "osascript").write_text(NOT_ALLOWED % apps, encoding="utf-8")
        (tools / "open").write_text(f'#!/bin/sh\necho "open $*" >> "{apps}"\n', encoding="utf-8")
        for tool in tools.iterdir():
            tool.chmod(0o755)
    os.environ.update(HOME=str(home), USERPROFILE=str(home), CFFIXED_USER_HOME=str(home), PATH=f"{tools}{os.pathsep}{os.environ['PATH']}")
    jarvis = start.copy_of(start.ROOT, tmp / "jarvis")
    config, port = start.settings(jarvis, tmp, tmp / "voices", "tiny.en")
    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    cfg["copied"]["enabled"] = cfg["actions"]["outlook"] = False
    config.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    wrong, run = [], start.Running(jarvis, tmp, config, port, "--mode", "text", "--mute")
    try:
        run.until("ready", lambda: "You: " in run.out, start.START_SECONDS)
        for text, right, *mac in ASKED:
            right = mac[0] if MAC and mac else right
            if words and not any(w in text.lower() for w in words):
                continue
            began = time.time()
            try:
                run.ask(text, lambda e: True, 20)
                entry = run.log()[run.seen - 1]
            except start.Broken as e:
                entry = {"error": str(e)}
            said = entry.get("reply") or f"({entry.get('error')})"
            if not entry.get("error") and not re.search(right, said, re.S):  # what takes him longer comes later
                try:
                    run.until("the rest", lambda: re.search(right, run.out.split(said)[-1], re.S), 15)
                    said += " ... " + run.out.split(said)[-1].strip()
                except start.Broken:
                    pass
            ok = not entry.get("error") and bool(re.search(right, said, re.S))
            print(f"\n{'ok   ' if ok else 'WRONG'} {text} => [{entry.get('local') or entry.get('route')}] {said} ({time.time() - began:.1f} s)", flush=True)
            if not ok:
                wrong.append(text)
            if run.p.poll() is not None:
                break
        run.sound()
        run.goodbye()
    except start.Broken as e:
        wrong.append(str(e))
    finally:
        run.kill()
        if apps.exists():
            print("\nOther apps he would have turned to:\n" + apps.read_text(encoding="utf-8")[:3000])
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n\n{len(wrong)} wrong:\n" + "\n".join(wrong) if wrong else "\n\nAll as it should be")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
