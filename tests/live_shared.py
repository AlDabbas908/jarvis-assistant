"""Two Jarvises that share one memory, for real: two copies of him are started and typed to, each with a Syncthing of its
own, connected to each other on this computer only.

    python tests/live_shared.py        (about a minute; needs `syncthing` on the PATH. Not for Windows)

No model is asked and no sound is made, and the Syncthing you may be using yourself isn't touched. It is no part of
GitHub's check, as that has no Syncthing.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from live_start import Broken, Running, copy_of, free_port, settings

ROOT = Path(__file__).resolve().parent.parent
FRIEND = "MFZWI3D-BONSGYC-YLTMRWG-C43ENR5-QXGZDMM-FZWI3DP-BONSGYY-LTMRWAD"  # an id from Syncthing's own documentation


class Computer:
    def __init__(self, tmp: Path, name: str):
        self.name, self.tmp = name, tmp / name
        self.tmp.mkdir()
        self.home = self.tmp / "home"
        self.st = self.home / ".config" / "syncthing"
        self.st.mkdir(parents=True)
        subprocess.run(["syncthing", "generate", f"--home={self.st}", "--no-default-folder"], check=True, capture_output=True)
        self.port, self.listen = free_port(), free_port()
        self.tree = ET.parse(self.st / "config.xml")
        self.id = self.tree.getroot().find("device").get("id")
        self.run = None

    def know(self, *others):
        root = self.tree.getroot()
        root.find("gui/address").text = f"127.0.0.1:{self.port}"
        o = root.find("options")
        for old in o.findall("listenAddress"):
            o.remove(old)
        for k, v in {"listenAddress": f"tcp://127.0.0.1:{self.listen}", "globalAnnounceEnabled": "false", "localAnnounceEnabled": "false", "relaysEnabled": "false",
                     "natEnabled": "false", "urAccepted": "-1", "crashReportingEnabled": "false", "reconnectionIntervalS": "5"}.items():
            e = o.find(k)
            e = ET.SubElement(o, k) if e is None else e
            e.text = v
        for id, name, address in others:
            d = ET.SubElement(root, "device", {"id": id, "name": name, "compression": "metadata"})
            ET.SubElement(d, "address").text = address
        self.tree.write(self.st / "config.xml")
        self.sync = subprocess.Popen(["syncthing", "serve", f"--home={self.st}", "--no-browser", "--no-restart"], stdout=open(self.tmp / "syncthing.txt", "w"), stderr=subprocess.STDOUT)

    def start(self):
        if self.run is None:
            self.jarvis = copy_of(ROOT, self.tmp / "jarvis")
            self.config, self.hud = settings(self.jarvis, self.tmp, self.tmp / "voices", "tiny.en")
        was, os.environ["HOME"] = os.environ["HOME"], str(self.home)
        try:
            self.run = Running(self.jarvis, self.tmp, self.config, self.hud, "--mode", "text", "--mute")
        finally:
            os.environ["HOME"] = was

    def ready(self):
        self.run.until("ready", lambda: "You: " in self.run.out, 120)

    def ask(self, text: str, words: str) -> str:
        return self.run.ask(text, lambda e: re.search(words, e.get("reply") or "", re.I))

    def said(self, words: str) -> int:
        return sum(e["event"] == "reminder" and bool(re.search(words, e["text"])) for e in self.run.log())

    def rest(self, path: str):
        key = self.tree.getroot().findtext("gui/apikey")
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/rest/{path}", headers={"X-API-Key": key}), timeout=5) as r:
            return json.load(r)

    def close(self):
        if self.run:
            self.run.kill()
        if getattr(self, "sync", None):
            self.sync.terminate()
            self.sync.wait(20)


def wait(what, true, seconds=40):
    began = time.time()
    while not true():
        if time.time() - began > seconds:
            raise Broken(f"after {seconds} seconds, still not {what}")
        time.sleep(0.2)
    print(f"\n[{time.time() - began:.1f} s until {what}]", flush=True)


def talk(pc: Computer, mac: Computer):
    wait("the Syncthings are connected", lambda: _connected(pc, mac))
    pc.start(), mac.start()
    pc.ready(), mac.ready()
    pc.ask("note this down: bring the poster board on Sunday", "note|down|got")
    mac.ask("remember that Mr Haddad is my physics teacher", "Haddad")
    pc.ask("every Sunday at 6, check my Gmail", "Sunday")
    pc.ask("share your memory with my Mac", "would go to Sams-Macbook-Air")  # the only one that is on
    pc.ask("yes", "This side is ready")
    wait("the folder is offered to the other", lambda: mac.rest("cluster/pending/folders"))
    mac.ask("share your memory", "STUDYPC is offering")
    mac.ask("yes", "Done")
    wait("both have heard from each other", lambda: all(len(list((c.jarvis / "workspace" / "shared-memory").glob("*.beat.json"))) == 2 for c in (pc, mac)), 90)
    time.sleep(6)
    mac.ask("read my notes", "poster board")
    mac.ask("what jobs do you have?", "Gmail")
    if "Haddad" not in (pc.jarvis / "notes.md").read_text(encoding="utf-8"):
        raise Broken("notes.md on the PC doesn't have the Mac's line")
    pc.ask("is your memory shared?", "running there now")
    mac.ask("delete my last note", "poster|deleted|gone")
    wait("the note is gone on the other", lambda: "poster" not in "".join(f.read_text(encoding="utf-8") for f in (pc.home / "Documents" / "Jarvis notes").glob("*.txt")))
    wait("its words are in nobody's folder", lambda: "poster" not in "".join(f.read_text(encoding="utf-8") for c in (pc, mac) for f in (c.jarvis / "workspace" / "shared-memory").glob("*.json")))
    pc.ask("remind me to stretch in 20 seconds", "stretch")
    wait("the reminder is said", lambda: pc.said("stretch") + mac.said("stretch"), 40)
    time.sleep(35)
    if (pc.said("stretch"), mac.said("stretch")) != (1, 0):
        raise Broken(f"the reminder was said {pc.said('stretch')} times on the PC and {mac.said('stretch')} on the Mac")
    for c in (pc, mac):
        folder = next(f for f in c.rest("config/folders") if f["id"].startswith("jarvis-memory-"))
        if {d["deviceID"] for d in folder["devices"]} != {pc.id, mac.id}:
            raise Broken("the folder is shared with somebody else")
    pc.ask("stop sharing your memory", "Stopped")
    if pc.rest("config/folders") or not (pc.jarvis / "notes.md").read_text(encoding="utf-8").count("Haddad"):
        raise Broken("stopping didn't take the folder out, or lost something")
    for c in (pc, mac):
        c.run.goodbye()
        c.run.sound()


def _connected(pc, mac) -> bool:
    try:
        return bool(pc.rest("system/connections")["connections"][mac.id]["connected"])
    except (OSError, KeyError):
        return False


def main() -> int:
    if not shutil.which("syncthing"):
        print("This needs Syncthing: https://syncthing.net")
        return 1
    tmp = Path(tempfile.mkdtemp(prefix="jarvis-shared-"))
    pc, mac = Computer(tmp, "pc"), Computer(tmp, "mac")
    try:
        pc.know((mac.id, "Sams-Macbook-Air", f"tcp://127.0.0.1:{mac.listen}"), (FRIEND, "Omar's laptop", "tcp://127.0.0.1:9"))
        mac.know((pc.id, "STUDYPC", f"tcp://127.0.0.1:{pc.listen}"))
        talk(pc, mac)
    except (Broken, OSError, subprocess.CalledProcessError, StopIteration) as e:
        print(f"\n\nFAILED: {type(e).__name__}: {e}\n({tmp})")
        return 1
    finally:
        pc.close(), mac.close()
    print("\nThey know the same things, and the reminder was said once.")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
