"""What Jarvis can see inside other apps on a real Mac. It only looks, prints no words from them, and opens nothing.

python tests/live_mac_apps.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from jarvis.actions.pc import ActionError  # noqa: E402
from jarvis.mac import native, office  # noqa: E402
from jarvis.mac.discord import MacDiscordWindow  # noqa: E402
from jarvis.mac.reach import App  # noqa: E402
from jarvis.mac.spotify import Player  # noqa: E402


def say(what, does):
    at = time.time()
    try:
        got = does()
    except ActionError as e:
        got = f"he says: {e}"
    except Exception as e:
        got = f"BROKE: {e.__class__.__name__}: {e}"
    print(f"{what}: {got} ({time.time() - at:.1f} s)")


def page():
    from jarvis.actions.front_text import make_front_text
    from jarvis.mac.pc import MacPC

    found = make_front_text(MacPC()).look()
    return f"{found.kind}, {len(found.parts)} parts, {sum(len(p[1]) for p in found.parts)} letters" if found else "nothing to read"


def parts(name):
    app = App(name)
    if not app.find():
        return "not open"
    kinds: dict = {}
    for e in app.window().inside():
        kinds[e.role] = kinds.get(e.role, 0) + 1
    return dict(sorted(kinds.items(), key=lambda k: -k[1])[:12])


def spotify():
    if not App("Spotify").find():
        return "not open"
    p = Player(None)
    return {"bar": bool(p._bar()), "queue button": bool(p.named("^Queue$"))}


def discord():
    d = MacDiscordWindow()
    return {"ready": d.ready(), "message box": bool(d.box_name())} if d.find() else "not open"


from jarvis.readings import Readings  # noqa: E402

say("allowed to look inside apps", native.may_control)
say("heat", Readings().thermal)
say("internet", lambda: (lambda n: {"router": n.router, "online": n.online})(Readings().net()))
say("disk trouble", Readings().failing_disks)
say("what is in front", page)
say("documents open", lambda: [(d.program, bool(d.path), d.changed) for d in office.MacOffice().open_now()])
for name in ("Google Chrome", "Discord", "Spotify"):
    say(name, lambda: parts(name))
say("Spotify's controls", spotify)
say("Discord's window", discord)
