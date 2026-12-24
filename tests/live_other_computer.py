"""One Jarvis asking another, for real: two copies of him, each with a Syncthing of its own, as in live_shared.py.

    python tests/live_other_computer.py        (about a minute; needs `syncthing` on the PATH. Not for Windows)

No model is asked and no sound is made. It is no part of GitHub's check, as that has no Syncthing.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from live_shared import Computer, _connected, wait
from live_start import Broken


def timed(c: Computer, text: str, words: str) -> str:
    c.run.seen, began = len(c.run.log()), time.time()  # what the other asked of this one is in its log too
    said = c.ask(text, words)
    print(f"[{time.time() - began:.1f} s]", flush=True)
    return said


def talk(pc: Computer, mac: Computer):
    essay = mac.home / "Documents" / "Physics IA draft.docx"
    essay.parent.mkdir(parents=True)
    essay.write_bytes(os.urandom(2_000_000))
    film = pc.home / "Documents" / "Beam test film.mp4"
    film.parent.mkdir(parents=True)
    film.write_bytes(os.urandom(60_000_000))
    for c in (pc, mac):
        (c.home / "Downloads").mkdir()
    pc.start(), mac.start()
    pc.ready(), mac.ready()
    wait("the Syncthings are connected", lambda: _connected(pc, mac))
    pc.ask("open Google Chrome on my MacBook", "aren't linked yet.*Shall I link them now")
    pc.ask("yes", "each could ask the other to do things")
    pc.ask("no", "keep it to this computer")
    pc.ask("Alright, I'll share your memory with my other computer", "each could ask the other to do things")  # as it was really heard
    pc.ask("yes", "This side is ready")
    wait("the folder is offered to the other", lambda: mac.rest("cluster/pending/folders"))
    mac.ask("share your memory", "STUDYPC is offering")
    mac.ask("yes", "Done")
    wait("both have heard from each other", lambda: all(len(list((c.jarvis / "workspace" / "shared-memory").glob("*.beat.json"))) == 2 for c in (pc, mac)), 90)
    key = lambda c: '"key"' in (c.jarvis / "workspace" / ".jarvis_shared.json").read_text(encoding="utf-8")
    wait("they have a key", lambda: key(pc) and key(mac))
    time.sleep(3)
    if any('"half"' in f.read_text(encoding="utf-8") for c in (pc, mac) for f in (c.jarvis / "workspace" / "shared-memory").glob("*.work.json")):
        raise Broken("half of the key is still in the folder")

    timed(pc, "is my Mac on?", "Yes.*running there")
    timed(pc, "open Google Chrome on my MacBook", "On your other computer: ")  # there may be no Chrome here: what counts is that it was asked there
    if "Google Chrome" not in str(mac.run.log()[-1]):
        raise Broken("the other wasn't asked for Chrome")
    timed(pc, "what's 15 percent of 240 on my Mac", "On your other computer: .*36")
    timed(mac, "what's 15 percent of 200 on my other computer", "On your other computer: .*30")
    timed(pc, "what's 10 percent of 50 on my Mac and what's 20 percent of 50 on my PC", "10")
    if "5" not in pc.run.log()[-1].get("other_half", ""):
        raise Broken("the other didn't do its part")
    timed(pc, "set a timer for 20 minutes on my Mac", "On your other computer: .*20 minutes")
    timed(pc, "undo that", "On your other computer: ")
    timed(pc, "shut down my Mac", r"On your other computer: Shut down.*\?")  # he asks there, and is answered from here
    timed(pc, "no", "On your other computer: ")
    timed(pc, "get my physics IA from my Mac", "Physics IA draft is here, sir, in Downloads")
    if (pc.home / "Downloads" / essay.name).read_bytes() != essay.read_bytes():
        raise Broken("the file isn't the same")
    timed(pc, "send the beam test film to my Mac", "Beam test film is on your other computer|on its way")
    there = mac.home / "Downloads" / film.name
    wait("the film is there", lambda: there.exists() and there.stat().st_size == film.stat().st_size, 60)
    timed(pc, "goodbye on my Mac", "stay on")
    wait("nothing is left in the folder", lambda: not any(list((c.jarvis / "workspace" / "shared-memory").glob("*.blob")) for c in (pc, mac)))
    mac.run.goodbye()
    time.sleep(4)
    timed(pc, "what's 25 percent of 80 on my Mac", "not running there")
    mac.start(), mac.ready()
    there = json.loads((mac.jarvis / "workspace" / ".jarvis_shared.json").read_text(encoding="utf-8"))["me"]
    wait("he is known to be back there", lambda: json.loads((pc.jarvis / "workspace" / "shared-memory" / f"{there}.beat.json").read_text(encoding="utf-8"))["open"], 90)
    timed(pc, "Try now.,", "On your other computer: .*20")
    mac.run.goodbye()
    mac.run = None
    time.sleep(4)
    mac.sync.terminate()
    wait("the other computer is gone", lambda: not _connected(pc, mac))
    timed(pc, "open Toddle on my Mac", "off, asleep or not on the internet")
    pc.run.goodbye()
    pc.run.sound()


def main() -> int:
    if not shutil.which("syncthing"):
        print("This needs Syncthing: https://syncthing.net")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="jarvis-other-"))
    pc, mac = Computer(tmp, "pc"), Computer(tmp, "mac")
    try:
        pc.know((mac.id, "Sams-Macbook-Air", f"tcp://127.0.0.1:{mac.listen}"))
        mac.know((pc.id, "STUDYPC", f"tcp://127.0.0.1:{pc.listen}"))
        talk(pc, mac)
    except (Broken, OSError, subprocess.CalledProcessError, StopIteration) as e:
        print(f"\n\nFAILED: {type(e).__name__}: {e}\n({tmp})")
        return 1
    finally:
        pc.close(), mac.close()
    print("\nEach did what the other asked, and said so when it couldn't.")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
