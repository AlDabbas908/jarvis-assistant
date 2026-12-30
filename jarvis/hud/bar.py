"""The menu in Jarvis.app. Only labels cross this way. A press never sends a label back as an order."""
from __future__ import annotations

import itertools
import json
import queue
import time
from datetime import datetime

from .. import known_as
from ..conversation import shown, unkept
from ..mac import IS_MAC
from ..quick_ask import label


def line(words):
    short = " ".join(label(str(words)).split())
    return short if len(short) <= 58 else short[:57] + "…"


def locked():
    if not IS_MAC:
        return False
    from ..mac.native import session_state
    try:
        return any(session_state())
    except Exception:
        return True


def document_fullscreen():
    """Only known document apps. A full-screen browser could be playing a film."""
    if IS_MAC:
        from ..mac.native import on_screen
        try:
            front = next(iter(on_screen()), {})
            return front.get("app") in ("Finder", "Microsoft Word", "Microsoft Excel", "Microsoft Outlook", "Microsoft OneNote", "TextEdit", "Pages", "Numbers", "Notes",
                                        "Mail", "Messages", "Calendar", "Reminders", "Obsidian", "Notion", "Claude", "ChatGPT", "Code", "Cursor", "Xcode", "Terminal")
        except Exception:
            pass
    return False


def waiting(brain):
    # Runner.awaiting can expire a question and discard a draft. Drawing must never do either.
    p = getattr(getattr(brain, "actions", None), "pending", None)
    return p if p and not p.parked and time.time() <= getattr(p, "expires", float("inf")) else None


class Bar:
    def __init__(self, hud):
        self.hud = hud
        self.restarting = False
        self.listening = 0  # how many apps read this
        self._replies = itertools.count(1)
        self._card = None
        self._today = 0
        self._next, self._needs = "", 0
        hud.bus.taps.append(self.hear)

    def hear(self, event, data):
        if event == "stage" and self.hud.window.away and self.hud.quick.available:
            card = self.hud.stage.card if "card" in self.hud.stage.open else None
            if card and card is not self._card and not data.get("quick"):
                self.hud.quick.opened += 1
                self.hud.quick.pin = False
                self.hud.quick.card = self.hud.quick.opened
            self._card = card
        if IS_MAC and event == "reply":
            # Match a menu row to a page row even if an answer arrives while the menu is open.
            data["reply_number"] = next(self._replies)
        if event == "state":
            self.restarting = data.get("state") == "offline" and not data.get("goodbye")
        if event in ("needs", "reply", "settings"):
            self._today = 0

    def blocked(self, check_screen=True):
        h, b = self.hud, self.hud.brain
        if getattr(getattr(b, "guest", None), "on", False):
            return "Guest mode"
        if getattr(getattr(b, "guard", None), "guarding", False):
            return "Guarding the computer"
        if h.lock.up or check_screen and locked():
            return "Locked"
        remote = getattr(b, "remote", None)
        if remote and remote.at_it():
            return "Private"
        if h.bus.showcase or h.bus.share or h.stage.presenting or getattr(getattr(b, "screen_share", None), "on", False):
            return "Private"
        if getattr(getattr(b, "gaming", None), "playing", None) or check_screen and h.window.covered() and not document_fullscreen():
            return "Out of the way"
        return ""

    def today(self):
        if time.monotonic() < self._today:
            return
        now, coming = datetime.now(), []
        for e in self.hud.today() or ():
            if not e["all_day"]:
                coming.append((datetime.fromisoformat(e["start"]), e["title"]))
        reminders = getattr(self.hud.brain, "reminders", None)
        for r in reminders.coming() if reminders else ():
            coming.append((r.at, r.what or r.kind))
        self._next = next((f"{at:%H:%M}  {unkept(line(title))}" for at, title in sorted(coming, key=lambda pair: pair[0].timestamp())
                           if at.date() == now.date() and at.timestamp() >= now.timestamp()), "")
        self._needs = len(self.hud.needs()["items"])
        self._today = time.monotonic() + 15

    def scene(self):
        h, bus = self.hud, self.hud.bus
        settings = h.cfg.raw.get("hud") or {}
        on = settings.get("top_bar", True)
        wall = h.wallpaper
        bare = {"on": bool(on), "returning": self.restarting, "ring": "idle", "state": "Restarting" if self.restarting else "Offline"}
        if bus.state == "offline":
            return bare
        if wall.mac and wall.on:
            bare["wallpaper"] = {}  # still wanted, but no windows while locked, sharing or in a game
        why = self.blocked()
        if why:
            return {**bare, "state": why}
        if h.banners:
            bare.update(h.banners.scene())
        if h.quick.available:
            bare["quick"] = h.quick.scene()
        label = False
        if "wallpaper" in bare and bus.state != "booting":
            from ..mac.wallpaper import scene

            bare["wallpaper"] = scene(h)
            label = bool(bare["wallpaper"]["visible"]) and wall.show_next and settings.get("wallpaper_private") is True
        before = self._today
        if on or label:
            self.today()
        if on:
            bare.update(self.menu())
        # The calendar can take time. A curtain that went up meanwhile wins.
        if why := self.blocked(check_screen=before != self._today):
            return {"on": bool(on), "state": why, "ring": "idle", **({"wallpaper": {}} if "wallpaper" in bare else {})}
        remote = getattr(h.brain, "remote", None)
        if label and self._next and not (remote and remote.at_it()):
            bare["wallpaper"]["next"] = shown(self._next)
        return known_as.shown(bare)

    def menu(self):
        h, bus = self.hud, self.hud.bus
        task, state = h.stage.task or {}, bus.state
        busy = state in ("routing", "thinking", "transcribing") or task.get("state") == "working"
        listening = state == "listening" or bus.mic.get("why") == "quick"
        ring = "voice" if bus.voice or state == "speaking" else "listen" if listening else "work" if busy else "idle"
        asks = bool(waiting(h.brain)) if getattr(h.brain, "actions", None) else task.get("state") == "waiting"
        title = task.get("title") if task.get("state") == "working" else next(
            (e.get("text") for e in reversed(bus.log) if e["event"] == "heard"), "")
        mic = bus.muted["mic"]
        word = {"voice": "Speaking", "listen": "Listening", "work": "Working" + (" on: " + line(title) if title else ""),
                "idle": "Waiting for your answer" if asks else "Starting" if state == "booting" else "Microphone muted" if mic else
                "Listening for his name" if bus.mic.get("mode") == "wake" or state == "standby" else "Ready"}[ring]
        recent = [e for e in reversed(bus.log) if e["event"] == "reply" and e.get("text")][:3]
        return {"state": word, "ring": ring, "ask": asks, "mic": mic, "voice": bus.muted["voice"],
                "still": h.easy.now()["movement"] == "less", "next": shown(self._next) or "Nothing else today", "needs": self._needs,
                "answers": [line(e["text"]) for e in recent], "numbers": [e.get("reply_number", 0) for e in recent],
                "talk": h.can_call and not mic, "can": dict(h.can_mute), "menu": True}

    def stream(self, out):
        bus = self.hud.bus
        q = bus.subscribe(without=("level", "voice_level", "quick_level", "music", "song", "lyrics", "match", "partial"), behind=True)
        last, sent = None, 0
        self.listening += 1
        try:
            while True:
                scene = self.scene()
                if scene != last or time.monotonic() - sent >= 5:
                    out.write(((json.dumps(scene, separators=(",", ":")) if scene != last else "") + "\n").encode())
                    out.flush()
                    last, sent = scene, time.monotonic()
                try:
                    q.get(timeout=1)
                    while True:
                        q.get_nowait()
                except queue.Empty:
                    pass
        finally:
            self.listening -= 1
            bus.unsubscribe(q)
