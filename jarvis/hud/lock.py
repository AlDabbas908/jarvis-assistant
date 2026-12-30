"""Jarvis on the lock screen (MacLock, a program that isn't in this repository): what he shows there, and what he does with
the vaults behind him.

MacLock keeps one connection to /api/lock open while it is locked, which is also how Jarvis knows the PC is
locked. Down it goes a line of JSON each time something changes: how he looks, his words, the cards he has up,
and where he wants the vaults. He never touches the lock itself: keys, clicks and the PIN stay with MacLock.

Anyone passing can read a locked screen, so by default (hud.lock_screen: private):
- only what came up since the PC was locked is shown, and beside him the longer jobs he has under way;
- anything about email, grades or passwords is replaced by a line saying it was kept back, until the user says
  "show it anyway". A job about a message, or a step of one, has no name there, and nobody reads what it asks.
"everything" shows it all; "status" shows only Jarvis himself, with no words or cards.
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime
from pathlib import Path

from .. import known_as
from .blocks import blocks
from ..model_names import job

MODES = ("auto", "aside", "dim", "hide", "front")
LEVELS = ("private", "everything", "status")
CAPTION_SECONDS = 12.0   # how long his last words stay under him
HEARD_SECONDS = 30.0
STICKY_SECONDS = 60.0   # "and what did she say?" just after an email is about the email
PRIVATE_TOOLS = ("email_", "whatsapp_", "message", "inbox_", "get_answer", "busy_replies", "hands_free", "send_later", "person_brief", "orders", "use_plugin")
PRIVATE_WORDS = re.compile(r"\b(e ?-?mails?|gmail|whats ?app|inbox|unread|grades?|report cards?|passwords?|passcodes?|pin (?:code|number))\b", re.I)
# In the name or the steps of a job, which stay up all the while, more is left out than in an answer.
# A list of words can't know everything private, so what a model or someone else wrote (notes, what happened) isn't shown at all.
PRIVATE_JOB = re.compile(
    r"\b(repl(?:y|ies)|messages?|text(?:s|ing)? \w+|discord|telegram|instagram|snapchat|dms?|(?:ask|tell|call|invite) (?!me\b|for\b|it\b)\w+|birthdays?|gifts?|presents? for|surprise|private|secret|personal"
    r"|doctors?|dr|dentists?|clinics?|hospitals?|medical|medicines?|medications?|symptoms?|diagnos\w+|biops\w+|blood tests?|therap\w+|counsell?\w+|psych(?:iatr|olog)ists?|depress\w+|anxiety|adhd|pregnan\w+|diabet\w+|cancer|diet|weight loss"
    r"|banks?|salary|payslips?|debts?|loans?|lend|borrow|owes?|credit cards?|invoices?|tax(?:es)?|visas?|passports?|lawyers?|divorce|breakup|girlfriend|boyfriend|dating)\b", re.I)
PRIVATE_KINDS = ("scam", "watch", "plugin")  # they are about someone's message, or may be
JOBS = 6  # as many as stand round him on the HUD
STEP = {"stuck": "failed", "working": "doing", "review": "waiting"}  # the marks MacLock has for a step
THREAD = {"waiting": "Waiting for you", "review": "Ready for you to look at", "failed": "Went wrong", "working": "Working", "done": "Finished"}
_PRIVATE_PART = re.compile(r"^## (?:Email|New messages)\n.*?(?=^## |\Z)", re.M | re.S)

_V = r"(?:(?:all|both) (?:of )?)?(?:the |my |your |those |these )?(?:vaults?|volts|vault network|notes network)"
_ASIDE = re.compile(rf"(?:move|get|push|put|slide|shove|clear|take|send) {_V} (?:out (?:of )?(?:the|my|your) way|aside|away|over|"
                    rf"(?:off )?to (?:the|one) sides?)|(?:make|clear) (?:some )?(?:room|space)(?: for (?:yourself|you))?")
_HIDE = re.compile(rf"(?:hide|remove|clear|lose|get rid of|take (?:away|off|down)) {_V}|(?:turn )?{_V} off|(?:turn off|switch off) {_V}|"
                   rf"(?:move|take|get|push|slide) {_V} off (?:the |my )?screen|take over (?:the |my )?(?:whole |entire )?(?:lock )?screen")
_DIM = re.compile(rf"(?:dim|fade|darken) {_V}(?: (?:down|out|a bit|a little))?")
_FRONT = re.compile(rf"(?:bring|put|move|get|slide|let) {_V} (?:back|up|in|forward|to the front)(?: (?:up|in|again))?|bring back {_V}|"
                    rf"(?:show|unhide|undim|brighten|restore|return)(?: me)? {_V}(?: again)?|(?:turn )?{_V} on")
_CLOSE = re.compile(r"(?:close|shut|leave|exit)(?: (?:the|that|this|my))?(?: .+)? vault|(?:zoom|go) (?:back )?out(?: again)?")
_OPEN = re.compile(r"(?:open|show(?: me)?|zoom in(?:to| on)?|zoom to|go (?:in)?to|bring up|pull up|focus on|enlarge)(?: up)? (?:the |my )?(.+)")
_REVEAL = re.compile(r"show (?:it|that|them|me|the (?:e ?mails?|card))(?: to me)?(?: here)? (?:anyway|here|now|on the lock ?screen)|show (?:it|that) here anyway|"
                     r"(?:it's|its|that's) (?:fine|ok|okay|only me)(?: to)? show (?:it|that)|reveal (?:it|that|the e ?mails?)")


def _plain(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", name.lower())).strip()


class LockScreen:
    def __init__(self, hud, level: str = "private"):
        self.hud, self.stage, self.bus = hud, hud.stage, hud.bus
        self.level = level if level in LEVELS else "private"
        self.vaults: list[str] = []   # their names, as MacLock draws them
        self.mode = "auto"            # what the user asked of the vaults; "auto" is Jarvis's own judgement
        self.opened, self.turn = "", 0  # the vault to open full screen ("" closes it); turn counts the asks
        self.since = 0.0
        self.words = {"heard": "", "heard_at": 0.0, "said": "", "said_at": 0.0}
        self.thinking = 0.0
        self.revealed = False
        self.gone = False             # shut down by the user, not only off to update himself
        self._mark: Path | None = None  # there while he is shut down
        self._left = 0.0
        self._viewers = 0
        self._sensitive = False       # this request is about something private
        self._sensitive_at = 0.0
        self._weather, self._weather_at = None, 0.0
        self._work, self._work_at = [], 0.0  # his longer jobs, looked up twice a second at most: this is asked for with every word he says
        self._lock = hud.stage._lock  # the same one: each calls the other
        self.bus.taps.append(self._heard)
        self.stage.lock = self

    # ---------- is the PC locked? ----------
    @property
    def up(self) -> bool:
        return self._viewers > 0

    def arrived(self, vaults: list[str]):
        """MacLock's lock screen is up and looking."""
        with self._lock:
            if not self._viewers and time.time() - self._left > 5:  # not just a dropped connection
                self.mode, self.opened, self.since = "auto", "", time.time()
                self.words = {"heard": "", "heard_at": 0.0, "said": "", "said_at": 0.0}
                self.revealed = self._sensitive = False
                self._sensitive_at = 0.0
            self._viewers += 1
            self.vaults = vaults

    def left(self):
        with self._lock:
            self._viewers -= 1
            self._left = time.time()

    # ---------- the vaults ----------
    def command(self, t: str) -> str | None:
        """Do what `t` (see normalize) asks of the lock screen. None if it's about something else."""
        for mode, pattern, said in (("aside", _ASIDE, "Out of the way."), ("hide", _HIDE, "Gone."), ("dim", _DIM, "Dimmed."),
                                    ("front", _FRONT, "Here they are.")):
            if pattern.fullmatch(t):
                if not self.up:
                    # "Make some room" or "clear the network" could be about anything when the PC isn't locked.
                    return "The vaults are on your lock screen, and it isn't up just now." if "vault" in t else None
                self.arrange(mode)
                return said
        if not self.up:
            return None
        if self._sensitive_now() and _REVEAL.fullmatch(t):
            self.revealed = True
            self._changed()
            return "There you are."
        if _CLOSE.fullmatch(t):
            if not self.opened and "vault" not in t:  # one opened with the mouse can be closed by name
                return None
            self.open_vault("")
            return "Closed."
        m = _OPEN.fullmatch(t)
        name = self.find(m[1]) if m else None
        if name:
            self.open_vault(name)
            return f"{name}, coming up."
        return None

    def find(self, said: str) -> str | None:
        """The vault the user means. A bare name is enough only when it is the whole name."""
        said = _plain(said)
        bare = re.sub(r" (?:vaults?|volts?|notes)$", "", said)
        names = {_plain(v): v for v in self.vaults}
        if bare in names:
            return names[bare]
        close = [v for k, v in names.items() if bare != said and len(bare) > 2 and (k.startswith(bare) or bare in k.split())]
        return close[0] if len(close) == 1 else None

    def arrange(self, mode: str):
        with self._lock:
            self.mode = mode
            if self.opened:
                self.open_vault("")
            self._changed()

    def open_vault(self, name: str):
        with self._lock:
            self.opened, self.turn = name, self.turn + 1
            self._changed()

    def act(self, arg: str) -> str:
        """The planner's `display` action: "vaults aside", "vaults open Physics", "vaults close"... ValueError if not."""
        verb, _, name = arg.strip().partition(" ")
        verb = {"hidden": "hide", "back": "front", "show": "front", "away": "aside"}.get(verb.lower(), verb.lower())
        if not self.up:
            raise ValueError("not locked")
        if verb in MODES:
            self.arrange(verb)
            return "Done."
        if verb == "close":
            self.open_vault("")
            return "Closed."
        found = self.find(f"{name} vault") if verb == "open" else None
        if not found:
            raise ValueError(arg)
        self.open_vault(found)
        return f"The {found} vault, on your lock screen."

    def about(self) -> str:
        """For the model's prompt."""
        if not self.up:
            return ""
        said = ("The PC is locked, and what you put on your display shows on its lock screen, in front of the user's note vaults"
                f" ({', '.join(self.vaults)}). To move those with display, target: vaults aside, vaults hide, vaults dim, "
                "vaults front, vaults open and a name, or vaults close. You can't unlock the PC.") if self.vaults else \
            "The PC is locked, and what you put on your display shows on its lock screen. You can't unlock it."
        return said if self.level == "everything" else said + " Email and other private things are kept off it."

    # ---------- what is private ----------
    def request(self, text: str):
        """A new request has come in."""
        with self._lock:
            now = time.time()
            if self._sensitive:
                self._sensitive_at = now
            self._sensitive, self.revealed = bool(PRIVATE_WORDS.search(text)), False
            self._sensitive |= now - self._sensitive_at < STICKY_SECONDS

    def using(self, tools):
        """What the plan for this request uses."""
        if any(t.startswith(PRIVATE_TOOLS) for t in tools):
            self._sensitive = True

    def keep_back(self):
        """What he is about to say isn't for anyone passing."""
        self._sensitive = True

    def _sensitive_now(self) -> bool:
        return self._sensitive or any(p.get("private") for p in (self.stage.card or {},) if "card" in self.stage.open)

    def is_private(self, text: str = "") -> bool:
        return self._sensitive or bool(PRIVATE_WORDS.search(text))

    def _private_job(self, text: str) -> bool:
        return bool(PRIVATE_WORDS.search(text) or PRIVATE_JOB.search(text))

    # ---------- following along ----------
    def _heard(self, event: str, data: dict):
        with self._lock:
            now = time.time()
            if event == "known" and data.get("do") == "forget":
                self.words.update(heard="", said="", heard_at=0, said_at=0)
            if event == "heard":
                self.words.update(heard=data.get("text", ""), heard_at=now, said="", said_at=0.0)
            elif event in ("partial", "reply", "error"):
                self.words.update(said=data.get("text") or data.get("message") or "", said_at=now)
            elif event == "voice" and data.get("on") and data.get("text") and not self.words["said"]:
                self.words.update(said=data["text"], said_at=now)
            elif event == "voice" and not data.get("on") and self.words["said"]:
                self.words["said_at"] = now  # his words stay a little after he stops
            elif event == "state":
                s = data.get("state")
                self.thinking = (self.thinking or now) if s in ("routing", "thinking") else 0.0
                self.gone = s == "offline" and bool(data.get("goodbye"))
                if self.gone:
                    self._leave_mark()

    def started(self, port: int):
        """He is up. MacLock leaves what is left of him floating behind the vaults from when he is shut down until
        now; a file says so, as he isn't there to ask and the PC may be locked later."""
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            return
        self._mark = Path(base) / "Jarvis" / f"shut-down-{port}"
        try:
            self._mark.unlink(missing_ok=True)
        except OSError as e:
            print(f"[lock] couldn't remove {self._mark}: {e}")

    def _leave_mark(self):
        if self._mark:
            try:
                self._mark.parent.mkdir(parents=True, exist_ok=True)
                self._mark.touch()
            except OSError as e:
                print(f"[lock] couldn't write {self._mark}: {e}")

    def _changed(self):
        self.bus.publish("lock")

    # ---------- what the lock screen draws ----------
    def scene(self) -> dict:
        if not self.bus.showcase and self.hud.weather and time.time() - self._weather_at > 60:
            self._weather, self._weather_at = self.hud.weather.latest(), time.time()  # can take a moment, so not in the lock
        # Read before the lock is taken: each queue has one of its own, and may be putting up a card with it held.
        if time.time() - self._work_at > 0.5:
            self._work_at = time.time()
            try:
                self._work = [j for j in self.stage.work() if j.get("kind") != "hands"]
            except Exception as e:  # one odd job mustn't end what the lock screen shows
                print(f"[lock] couldn't read his jobs: {e!r}")
        work = [] if self.bus.showcase or self.level == "status" else self._work
        song = {}
        if self.hud.song and not self.bus.showcase and self.level != "status":
            try:
                song = self.hud.song.shown() or {}
            except Exception as e:  # it can end just as it is read
                print(f"[lock] couldn't read the song: {e!r}")
        with self._lock:
            if self.bus.showcase:
                status = self.hud.status()
                return {**status, "off_record": self.bus.off_record and not (self.bus.showcase.get("show") or {}).get("guest"), "wake": status.get("name", "Jarvis"), "jobs": [], "more": 0, "note": "", "song": "", "panels": [], "heard": "", "said": "", "glance": "", "vaults": {"mode": "hide", "open": "", "turn": 0}}
            now, bus, stage, quiet, w = time.time(), self.bus, self.stage, self.level == "status", self._weather
            open_all = self.level == "everything" or self.revealed
            heard, said = self.words["heard"], self.words["said"]
            kept = not open_all and (self.is_private(heard) or self.is_private(said))
            if quiet or kept or now - self.words["heard_at"] > HEARD_SECONDS:
                heard = ""
            if quiet or kept or not (bus.voice or now - self.words["said_at"] < CAPTION_SECONDS):
                said = ""
            timers = [r for r in list(getattr(getattr(self.hud.brain, "reminders", None), "items", [])) if r.kind == "timer" and not getattr(r, "private", False)]
            due = min((r.at.timestamp() for r in timers), default=0)
            jobs = [self._job(j, open_all) for j in work]
            return {
                **self.hud.status(), "off_record": self.bus.off_record, "name": self._called(), "wake": known_as.name(), "jobs": jobs[:JOBS], "more": max(0, len(jobs) - JOBS), "note": self._note(jobs),
                "song": " · ".join(filter(None, (song.get("title"), song.get("artist"))))[:90] if song.get("playing") else "",
                "goodbye": self.gone, "colour": {"friday": "friday", "ultron": "ice", "edith": "#5ce896", "own": (bus.own or {}).get("colour")}.get(bus.character) or stage.colour, "faculty": stage.faculty, "thinking": self.thinking,
                "until": bus.mic.get("until") or 0, "timer": due if now < due <= now + 3600 else 0,
                "heard": heard[:200], "said": said[:600], "glance": "" if quiet or not w else f"{round(w['temp'])}° {w['text']}",
                "vaults": {"mode": self.mode, "open": self.opened, "turn": self.turn},
                "panels": [] if quiet else self._panels(open_all),
            }

    def _called(self) -> str:
        """Who has the voice just now (cast.py)."""
        who = self.bus.character
        return known_as.name() if who == "jarvis" else (self.bus.own or {}).get("name") or known_as.name() if who == "own" else who.capitalize()

    def _note(self, jobs: list[dict]) -> str:
        """What he is up to while he stands by, in a few words."""
        brain, asks = self.hud.brain, [j for j in jobs if j["state"] == "asking"]
        lessons, guard = getattr(brain, "lessons", None), getattr(brain, "guard", None)
        if self.bus.away:
            return f"On your {self.bus.away}"
        if lessons and lessons.shown().get("on"):
            return "Taking notes"
        if asks:
            return f"{asks[0]['title']} needs you" if len(asks) == 1 else f"{len(asks)} jobs need you"
        if guard and getattr(guard, "guarding", False):
            return "Keeping an eye on things"
        return "Voice muted" if self.bus.muted.get("voice") else ""

    def _job(self, j: dict, open_all: bool) -> dict:
        """One of his longer jobs, as a light beside him: its name, how it goes, and how far it is (-1: nobody knows)."""
        state, title, how = j["state"], j["title"], j["detail"]
        kept = not open_all and (j["kind"] in PRIVATE_KINDS or self._private_job(title))
        if kept:
            title = "Private job"
        if state == "asking":
            how = "Needs you"
        elif state == "failed":
            how = "Not finished"
        elif state == "running" and not open_all and (kept or j["kind"] == "errand" or self._private_job(how)):  # its steps are in a model's words
            step = re.search(r"Step \d+ of \d+", how)
            how = step[0] if step else "Working on it"
        elif step := re.fullmatch(r"(.+) · (Step \d+ of \d+)", how):
            how = f"{step[2]}: {step[1]}"
        done = j["progress"]
        return {"id": j["id"], "state": state, "title": title[:1].upper() + title[1:], "how": how, "done": -1 if done is None else round(done, 2), "listening": bool(j.get("listening"))}

    def _panels(self, open_all: bool) -> list[dict]:
        stage = self.stage
        shown = [p for p, o in stage.open.items() if o.get("at", 0) >= self.since]
        if stage.focus in shown:
            shown = [stage.focus]
        shown.sort(key=lambda p: p != "card")
        return [p for p in (self._panel(p, open_all) for p in shown) if p][:3]

    def _panel(self, name: str, open_all: bool) -> dict | None:
        stage = self.stage
        if name == "card" and stage.card:
            c, text = stage.card, stage.card["text"]
            if c["kind"] in ("voice", "spending", "went_wrong", "black_out", "what_colour"):  # even with "show everything"
                return None
            if not open_all:
                if c["kind"] == "briefing":
                    text = _PRIVATE_PART.sub("", text).strip() or "Nothing else on."
                elif c.get("thread") and not c["thread"].get("person") and not self._private_job(c["title"]):
                    return self._thread(c, False)
                elif c["kind"] == "project" and c.get("project"):
                    return self._project(c, False)
                elif c.get("private"):
                    return self._cover("Kept private", "This one stays off the lock screen, since anyone passing could read it.")
            if c.get("thread"):
                return self._thread(c, True)
            if c["kind"] == "project" and c.get("project"):
                return self._project(c, True)
            count, at = len(stage.cards), stage._card_at()
            side = f"To {c['to']}" if c.get("to") else f"{at + 1} of {count}" if count > 1 and at >= 0 else ""
            body = [{"t": "p", "runs": [[p, ""]]} for p in re.split(r"\n\s*\n", text)] if c["kind"] == "email" else blocks(text)
            return {"kind": "card", "title": c["title"], "side": side, "blocks": body}
        if name == "weather" and self._weather:
            w = self._weather
            return {"kind": "weather", "title": w.get("place") or "Weather", "side": "", "now": w["temp"], "text": w["text"],
                          "icon": "moon" if w["icon"] == "clear" and not w.get("is_day", True) else w["icon"],
                          "facts": f"Feels {round(w['feels'])}°, humidity {round(w['humidity'])}%, wind {round(w['wind'])} km/h",
                          "days": [[datetime.fromisoformat(d["date"]).strftime("%a"), d["icon"], round(d["max"]), round(d["min"])]
                                   for d in w["days"][:5]]}
        if name == "timers":
            reminders = getattr(self.hud.brain, "reminders", None)
            items = reminders.coming()[:8] if reminders else []
            return {"kind": "timers", "title": "Reminders", "side": "", "rows": [
                [(r.what[:1].upper() + r.what[1:] if r.kind != "alarm" else "") or r.kind.capitalize(), r.at.timestamp()] for r in items]}
        if name == "task" and stage.task:
            t = stage.task
            if t.get("private") and not open_all:
                return self._cover("Email", {"waiting": "I need an answer from you before I go on."}.get(
                    t["state"], "I'm working on your email. The details stay off the lock screen."))
            side = {"waiting": "Waiting for you", "done": "Done", "failed": "Stopped", "cancelled": "Cancelled"}.get(t["state"], "")
            return {"kind": "steps", "title": t["title"] or "Steps", "side": side, "ask": t["question"],
                    "rows": [[s["state"], s["label"], s["note"] if s["state"] == "failed" else (s["moves"] or [""])[-1]] for s in t["steps"]]}
        if name == "system":
            from . import system_stats

            s = system_stats()
            rows = [[label, s[k], f"{round(s[k])}%"] for k, label in
                    (("cpu", "Processor"), ("ram", "Memory"), ("disk", "Disk"), ("battery", "Battery")) if k in s]
            return {"kind": "card", "title": "System", "side": "", "blocks": [{"t": "bars", "rows": rows, "top": 100}]}
        if name == "models":
            rows = [f"- **{j['title']}**: {j['by']}" for j in map(job, map(self.hud.pick, self.hud.cfg.routes.values()))]
            return {"kind": "card", "title": "Models", "side": "", "blocks": blocks("\n".join(rows))}
        if name == "pipelines":
            rows = [f"- **{p['name']}**: “{p['triggers'][0]}”" for p in self.hud.lists()["pipelines"][:10] if p["triggers"]]
            return {"kind": "card", "title": "Routines", "side": "", "blocks": blocks("\n".join(rows) or "None yet.")}
        if name == "log":
            said = [f"**{'You' if e['event'] == 'heard' else 'Me'}:** {e['text']}" for e in self.bus.log if e.get("text")
                    and e["event"] in ("heard", "reply")][-6:]
            return {"kind": "card", "title": "Our conversation", "side": "", "blocks": blocks("\n\n".join(said))} if open_all else \
                self._cover("Kept private", "Our conversation stays off the lock screen, since anyone passing could read it.")
        if name == "needs":
            rows = [f"- **{i['title']}**, {i['when']}: {i['note']}" for i in self.hud.needs()["items"]]
            return {"kind": "card", "title": "What needs you", "side": "", "blocks": blocks("\n".join(rows) or "Nothing just now.")} if open_all else \
                self._cover("Kept private", "What needs you stays off the lock screen, since anyone passing could read it.")
        return None  # the live view: a picture of the desktop has no place on a lock screen

    def _thread(self, c: dict, open_all: bool) -> dict:
        """The page of one job (thread_page.py): its steps, what happened lately and what it made. What it asks, was told, noted and
        made, and the messages it has ready, are for the user alone."""
        t, ok = c["thread"], lambda text: open_all or not self._private_job(text)
        rows = [[STEP.get(s["state"], s["state"]), s["what"] if ok(s["what"]) else "A private step", s["note"] if open_all else ""] for s in t["steps"]]
        log, files = (t["log"][:5], t["files"]) if open_all else ([], [])  # the newest is first; a question can be among them, or what someone said
        waiting, question = len(t["waiting"]), t["question"]
        text = []
        if log:
            text += ["### What happened", *(f"- **{r['at']}** {'You: ' if r['yours'] else f"{r['by']}: " if r.get('by') else ''}{r['what']}" for r in log)]
        if files:
            text += ["### Files" if len(files) > 1 else "### File", *(f"- {f}" for f in files[:6])]
        elif made := len(t["files"]):
            text += [f"It has made {made} file{'s' if made > 1 else ''}."]
        if waiting:
            text += ["", f"{waiting} message{'s wait' if waiting > 1 else ' waits'} for your yes."]
        if not open_all and (question or waiting or t["log"] or t["files"] or any(r[1] == "A private step" or s["note"] for r, s in zip(rows, t["steps"]))):
            text += ["", "*Say “show it anyway” to see all of it here.*"]
        return {"kind": "steps", "title": c["title"], "side": t["status"], "rows": rows, "blocks": blocks("\n".join(text)) if text else [],
                "ask": "" if not question else question["q"] if open_all else "It has a question for you.", "how": "Say your answer." if open_all else "Ask me what it is."}

    def _project(self, c: dict, open_all: bool) -> dict:
        """A Claude project (project_room.py): its threads and how each one stands."""
        p = c["project"]
        ok = lambda text: open_all or not self._private_job(text)  # noqa: E731
        rows = [[STEP.get(t["state"], t["state"]), t["title"] if ok(t["title"]) else "A private thread", (open_all and (t["asks"] or t["note"])) or THREAD.get(t["state"], "")] for t in p["threads"]]
        more = len(rows) - 12
        text = ([f"And {more} more."] if more > 0 else []) + ([] if open_all else ["", "*Say “show it anyway” to see what each one needs.*"])
        return {"kind": "steps", "title": c["title"] if ok(c["title"]) else "Private project", "side": f"{p['done']} of {p['of']} finished" if p["of"] else "", "rows": rows[:12], "ask": "", "how": "",
                "blocks": blocks("\n".join(text)) if text else []}

    @staticmethod
    def _cover(title: str, why: str) -> dict:
        return {"kind": "card", "title": title, "side": "", "private": True,
                "blocks": [{"t": "p", "runs": [[why, ""]]}, {"t": "p", "runs": [["Say “show it anyway” to see it here.", "i"]]}]}
