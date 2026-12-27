"""The first evenings of somebody who has just installed him: no email, no WhatsApp, no school site and no Tailscale, and one plan only, with
the real models. Whole conversations, as most of what goes wrong is in the second and third thing said: "do the first step for me",
"no, that's not what I meant", "just do it".

Everything he could touch is a stand-in (tests/together.py), and it runs in pytest so that conftest.py keeps him from the microphone, the
screen and the user's own files. Not one of the ordinary tests: it needs a sign-in and uses some of the plan.

    python tests/live_newcomer.py                all of them, with ChatGPT, which is what most friends have
    python tests/live_newcomer.py --claude
    python tests/live_newcomer.py phone_steps vague --times=3
"""
from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import time
import traceback
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from jarvis.suggestions import alike  # noqa: E402

INSTALLS = r"install:Tailscale|Tailscale, (?:by|from).*Shall I install"
# Each thing said, with what there must be in what he did or answered (a pattern over both), and what there mustn't be.
TALKS = {
    "phone_steps": [("Connect my phone", "Tailscale", ""), ("What? Do the first step of connecting my phone for me.", INSTALLS, "match|watch"), ("yes", "install:Tailscale", "")],
    "phone_install": [("How do I get you on my phone?", "phone", ""), ("Okay, install Tailscale on this PC for me", INSTALLS, "watch"), ("yeah go for it", "install:Tailscale", "")],
    "phone_ask": [("connect to my iPhone please", "Tailscale", ""), ("I don't know what that is, can you just do it?", rf"{INSTALLS}|private|network", "match|watch"), ("ok do it", "install:Tailscale|install", "")],
    "download": [("download Chrome for me", r"Chrome.*Shall I install|install:Google Chrome", "match|queue"), ("yes", "install:Google Chrome", "")],
    "get_app": [("I need something to play video files, can you get me VLC", "VLC.*Shall I install|install:VLC", ""), ("do it", "install:VLC", "")],
    "vague": [("help me with my homework", r"\?|which|what", "Say it like this"), ("it's maths, simultaneous equations", r"equation|\bx\b|solve", ""), ("2x + y = 7 and x - y = 2", r"x (?:=|is|equals) (?:3|three)", "")],
    "faster": [("my computer is slow, make it faster", r"memory|processor|CPU|Chrome|storage|startup|slow", "dream|aloud"), ("okay, fix it", r"Shall I|close|Chrome|done", "Say it like this")],
    "not_that": [("play some music", r"play_music|spotify|media|what|Playing", ""), ("no, I meant on YouTube", r"youtube", ""), ("something calm", r"youtube|play|calm", "")],
    "email_missing": [("send an email to my teacher saying I'll be late", r"isn't connected|connect", ""), ("okay, connect it then", r"setup|set up", ""), ("can you do that for me", r"setup|set up", "Say it like this")],
    "whatsapp_missing": [("text Omar that I'm on my way", r"connected|WhatsApp", ""), ("how do I connect it", r"setup|set up|code|scan", "")],
    "what_can": [("what can you do?", r"\w", ""), ("cool, show me something", r"\w", "Say it like this"), ("something else", r"\w", "Say it like this")],
    "reminder": [("remind me about the thing tomorrow", r"\?|remind", ""), ("take the bins out, at 8 in the morning", r"reminder|8|eight", "")],
    "open_write": [("open notepad and write a shopping list with milk eggs and bread", r"open.*(?:type_text|milk)", ""), ("add butter", r"type_text|butter", ""), ("save it", r"press|sav", "")],
    "broken": [("the sound isn't working", r"sound|speaker|volume|headset", ""), ("I don't know, you fix it", r"sound|speaker|volume|fix|play", "Say it like this|which feature")],
    "wifi": [("why is my internet so bad", r"internet|connection|Wi-?Fi|ping|speed", ""), ("so what do I do", r"router|closer|restart|cable|close|nothing|internet|website|check", "Say it like this")],
    "wallpaper": [("change my wallpaper to something cool", r"wallpaper|picture|look", ""), ("no, a space one", r"space|galaxy|wallpaper|picture", "")],
    "search": [("find me a cheap flight to Istanbul", r"flight|flying|fares|Istanbul", ""), ("well open the page then", r"open|search|http", "Say it like this")],
    "first_step": [("how do I back up my laptop?", r"\w", ""), ("do step one for me", r"open|setting|backup|OneDrive|drive|copy", "Say it like this|match|which step")],
    "discord": [("how do I turn on two factor on Discord", r"settings|account|auth", ""), ("can you do the first bit", r"open|discord|setting", "Say it like this")],
    "game": [("my game keeps lagging", r"\w", ""), ("Rocket League", r"Rocket League|graphics|fps|measure|setting|smooth", ""), ("yes do that", r"\w", "Say it like this")],
    "complain": [("turn the volume to 30", r"volume", ""), ("that's not what I asked, I wanted the brightness down", r"brightness|screen|setting", "Say it like this"), ("just do it", r"brightness|screen|setting|open", "Say it like this")],
    "essay": [("write my essay for me", r"\?|topic|about", ""), ("it's on climate change, 200 words, just write it", r"climate|written|document|card", ""), ("put it in a word document", r"word|document|docx|open|made|making", "Say it like this")],
    "translate": [("how do you say where's the station in Turkish", r"istasyon|gar", ""), ("say it slower", r"istasyon|gar|slow|tas", "Say it like this")],
    "name": [("what's my name", r"\w", ""), ("call me Sam", r"Sam|Noted", ""), ("what do I like to be called", r"Sam", "")],
    "timer": [("set a timer", r"how long|minutes|\?", ""), ("ten", r"timer|10|ten", ""), ("actually make it fifteen", r"15|fifteen", "")],
    "folder": [("make a folder on my desktop called school", r"school|folder", ""), ("put my pdfs in it", r"pdf|file|move|folder", "Say it like this")],
    "screenshot": [("take a screenshot and send it to me", r"screenshot", ""), ("where did it go", r"screenshot|clipboard|folder|pictures|saved", "Say it like this")],
    "gaps": [("look into the best laptops under 500 dinars for me", r"looking into|look into|few minutes", "Claude"), ("now plan my trip to Aqaba", r"trip|Aqaba|Claude", "Say it like this"),
             ("okay, do what you can then", r"\w", "Say it like this")],
    "gym": [("make me a gym playlist", r"play", ""), ("fine, just play something for the gym", r"play", "Say it like this")],
    "gmail": [("check my Gmail for anything from the bank", r"Gmail|email", ""), ("so what can you do about it", r"set ?up|Outlook|connect|open|Gmail", "Say it like this")],
    "news": [("what's happening in the news", r"\w", "can't|unable"), ("tell me more about the second one", r"\w", "Say it like this|which one")],
}
BAD = re.compile(r"Say it like this|couldn't make out what you'd like|not sure how to do that|control phrase", re.I)


class Apps:
    """The list of apps there are, and what was put on."""
    mac = False
    KNOWN = {"tailscale": "Tailscale", "chrome": "Google Chrome", "google chrome": "Google Chrome", "vlc": "VLC media player", "vlc media player": "VLC media player", "steam": "Steam"}

    def find(self, name):
        from jarvis.app_catalogue import App

        name = self.KNOWN.get(name.strip().lower())
        return [App(f"{name.split()[0]}.{name.split()[0]}", "winget", name, "1.0")] if name else []

    def like(self, name):
        return []


class Ear:
    last_interrupted = False

    def __init__(self):
        self.said, self.began, self.first = [], time.monotonic(), 0.0

    def say(self, what):
        for piece in [what] if isinstance(what, str) else what:
            self.first = self.first or time.monotonic() - self.began  # how long it was quiet
            self.said.append(piece)


def newcomer(folder, monkeypatch, plan):
    """Jarvis as he is after the installer, with nothing connected."""
    import test_app_manager
    import test_guide
    import test_phone

    monkeypatch.setattr(test_app_manager, "catalogue", lambda at: Apps())
    j = test_guide.everything.__wrapped__(folder, monkeypatch, SimpleNamespace(addfinalizer=lambda close: None))
    vars(j.services).pop("ask", None)  # the real one again
    if plan == "claude":
        found = Path.home() / ".local/bin/claude.exe"
        j.services.claude.command, j.services.only = str(found) if found.exists() else "claude", "Claude"
    else:
        from jarvis.codex_server import CodexServer

        server = CodexServer(workdir=folder, command=j.cfg.codex.get("command", "codex"), timeout=120)
        j.services._codex, j.services.only = lambda: server, "ChatGPT"
    # And what is made with the other plan isn't there, as when only one is set up.
    if plan == "claude":
        j.services.chatgpt = False
        gone = ("plugins", "orders")
        j.services.claude.with_connectors = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("nobody's own Spotify is touched here"))
    else:
        j.services.claude, j.services.only = None, ""
        gone = ("errands", "missions", "skills", "skill_maker", "projects", "room")
        if j.playlists:
            j.playlists.ask = None
    for part in gone:
        for whose in (j, j.actions):
            if hasattr(whose, part):
                setattr(whose, part, None)
    j.memory.learn = None
    raw = j.cfg.raw
    raw["actions"] = {**(raw.get("actions") or {}), "outlook": False, "email": False}
    raw["messages"], raw["toddle"] = {"enabled": False}, {"enabled": False}
    hands = j.actions
    hands.messages = hands.toddle = hands.replies = hands.people = hands.gather = hands.answers = hands.busy = hands.inbox = j.replies = j.inbox = None
    monkeypatch.setattr("jarvis.phone.Tailscale.program", staticmethod(lambda: None))
    j.phone.net = test_phone.Tailscale()
    j.phone.install = j.apps.offer if j.apps else None
    if hands.updates:
        answer = hands.updates.answer
        hands.updates.answer = lambda kind, sure=True: answer(kind, sure) if kind != "setup" else ("Opening my setup.", "") if sure else ("Shall I open my setup, sir? I can't do anything else while it's open.", "setup")
    from jarvis.maker import Maker

    made = Maker(lambda *a, **k: None, path=folder / "making.json", talk=j._talk_in_full)
    made._go = lambda: None  # what there is to make is written down, and that is all
    j.use_maker(made)
    for looks in (j.research, j.legion, j.deals):
        if looks:
            looks.ask = lambda *a, **k: {"title": "Laptops", "answer": "The Aspire is the best of them.", "report": "The Aspire.", "sources": []}
    if j.apps:
        j.apps.installer = test_app_manager.Fake(folder, [])
        j.apps.look = lambda: __import__("jarvis.app_running", fromlist=["Look"]).Look([], [])
    return j


def held(name, folder, monkeypatch, plan) -> str:
    from jarvis.main import handle_command, respond

    out, wrong, before = [f"===== {name}"], 0, ""
    with redirect_stdout(io.StringIO()):
        j = newcomer(folder, monkeypatch, plan)
    for said, want, never in TALKS[name]:
        ear, calls, began = Ear(), len(j.actions.pc.calls), time.monotonic()
        put_on = len(j.apps.installer.did) if j.apps else 0
        noise = io.StringIO()
        try:
            with redirect_stdout(noise):
                command = j.command(said)
                entry = {"local": command} if command and handle_command(command, said, j, ear) else respond(j, ear, said) or {}
        except Exception:
            entry = {"error": traceback.format_exc()[-600:]}
        reply = " ".join(ear.said) or str(entry.get("reply") or entry.get("error"))
        did = [" ".join(map(str, c))[:200] for c in j.actions.pc.calls[calls:]]
        if j.apps:
            time.sleep(.3)
            did += [f"{verb}:{app}".replace("Google.Google", "Google Chrome").replace(".", " ") for verb, app in j.apps.installer.did[put_on:]]
        whole = f"{reply} | {' ; '.join(did)} | {[s.get('tool') for s in entry.get('steps') or []]}"
        why = [] if re.search(want, whole, re.I | re.S) else ["not what was wanted"]
        why += ["what it mustn't be"] if never and re.search(never, reply, re.I) else []
        why += ["a dead end"] if BAD.search(reply) else []
        why += ["the same again"] if alike(reply, before) else []
        why += ["an error"] if entry.get("error") else []
        before, wrong = reply, wrong + bool(why)
        out.append(f"{'WRONG' if why else 'right'} [{name}] {said}\n    {reply[:500]}\n    did {did} | steps {[(s.get('tool'), s.get('target', ''), s.get('error', '')) for s in entry.get('steps') or []]} | {entry.get('route')} {entry.get('local') or ''}"
                   f"{' <- ' + str(entry['handed_over']) if entry.get('handed_over') else ''} {'| put as ' + str(entry['put_as']) if entry.get('put_as') else ''} | quiet {ear.first:.1f} s, all {time.monotonic() - began:.1f} s{' | ' + ', '.join(why) if why else ''}")
    return "\n".join(out)


_names, (_part, _of) = os.environ.get("LIVE_ONLY", "").split() or list(TALKS), map(int, os.environ.get("LIVE_PART", "0/1").split("/"))


@pytest.mark.parametrize("name", _names[_part::_of])
def test_live(name, tmp_path, monkeypatch):
    print("\n" + held(name, tmp_path, monkeypatch, os.environ.get("LIVE_WITH", "chatgpt")), flush=True)


def main(args):
    times = int(next((a[8:] for a in args if a.startswith("--times=")), 1))
    names = ([a for a in args if not a.startswith("--")] or list(TALKS)) * times
    env = {**os.environ, "PYTHONUTF8": "1", "LIVE_WITH": "claude" if "--claude" in args else "chatgpt", "LIVE_ONLY": " ".join(names)}
    parts = [subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider", __file__], cwd=ROOT, env={**env, "LIVE_PART": f"{i}/6"},
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") for i in range(6)]
    told = "".join(p.communicate()[0] for p in parts)
    print(told)
    right, wrong = (len(re.findall(rf"^{mark} \[", told, re.M)) for mark in ("right", "WRONG"))
    print(f"\n{right} of {right + wrong} turns went as they should.")
    for what, found in (("Quiet before his first word", r"quiet ([\d.]+) s"), ("Until he had finished", r"all ([\d.]+) s")):
        took = sorted(float(x) for x in re.findall(rf"\| .*{found}", told)) or [0]
        print(f"{what}: half within {took[len(took) // 2]:.1f} s, nine in ten within {took[len(took) * 9 // 10]:.1f} s, longest {took[-1]:.1f} s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1:])
