"""He tries himself out at night and says in the morning what is broken: "I tried myself out last night, sir. Looking up lyrics no longer finds a song it knows."

Most of what he can do needs this computer: its apps, its screen, its versions of things. So each night, once nobody is there, he does two things:

1. He really does what can be done with nobody noticing (trials.py): reads the weather, looks a song up, opens a page of his in a Chrome that nobody sees, makes
   a document and throws it away.
2. He asks a copy of himself every example in his guide (rehearsal.py). The copy can reach nothing, so it shows whether his own code fails on the way, and no
   more than that. The list he shows keeps the two apart, and says what neither can show.

- Nothing is sent, played, clicked, typed, printed or changed. ChatGPT and Claude get one tiny question each.
- He begins once the computer has been left alone for 20 minutes at night (90 by day) and is plugged in, once a night. He stops as soon as somebody is back, and goes on later.
- What failed is tried once more before he believes it. Each trouble is brought up once, and again after a week. When all is well he says nothing, but for the first
  time on a new version of himself.
- An error in his own code goes to fixes.py, which has its own rules and asks for its own yes.
- Whether the user is signed in everywhere is for the morning check (morning_check.py). Here that only means that something couldn't be tried.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from . import failures
from . import online
from .faults import without_words
from .morning_check import _and
from .rehearsal import STUCK, put_settings
from .trials import TRIALS, Bench, Broken, NotHere, Trial, Unsure

SETTLE = timedelta(minutes=10)          # after he starts: the computer has enough to do
AGAIN = timedelta(minutes=20)           # before he looks again after something stopped him
REMIND = timedelta(days=7)
BACK = 120                              # seconds: touched since then, and somebody is there
ALONE_AT_NIGHT, ALONE_BY_DAY = 20 * 60, 90 * 60
REHEARSAL_MINUTES = 20                  # it takes one or two
MOST_STUCK = 5                          # how often the copy is started again after a sentence that never ended
ENOUGH = 0.5                            # of what was said to the copy has to have come to something, or it wasn't a copy worth the name
NEVER = "anything that sends, plays, clicks, types, prints, deletes or buys, your microphone and your camera"

_TEST = r"(?:self ?tests?|tests? of yourself)"
_YOURSELF = r"(?:yourself(?: out)?|(?:out )?(?:all )?(?:of )?your(?: own)? (?:features|abilities|skills|functions))"
_NIGHTLY = r"(?:at night|every night|each night|overnight|while i(?:'m| am) asleep|while i sleep)"
_NOW = re.compile(rf"(?:test|try) {_YOURSELF}(?: (?:now|again|right now))*|(?:run|do|start) (?:a |your |the |another )?{_TEST}(?: (?:now|again|right now))*|(?:check|test|see) (?:that|whether|if) all (?:of )?your (?:features|abilities) (?:still )?work")
_ON = re.compile(rf"(?:(?:start|you can|you may) )?(?:test|testing|try|trying) {_YOURSELF} {_NIGHTLY}|(?:turn|switch) (?:on (?:your |the )?(?:nightly )?{_TEST}|(?:your |the )?(?:nightly )?{_TEST} (?:back )?on)")
_OFF = re.compile(rf"(?:stop|don't|do not|never|quit) (?:test|testing|try|trying) {_YOURSELF}(?: {_NIGHTLY}| any ?more)*|(?:turn|switch) (?:off (?:your |the )?(?:nightly )?{_TEST}|(?:your |the )?(?:nightly )?{_TEST} off)|(?:stop|no more) (?:your |the )?(?:nightly )?{_TEST}")
_HOW = re.compile(rf"how did (?:your|the|that|last night's) (?:last |nightly )?{_TEST} go|(?:what did|did) (?:your|the|last night's) (?:last |nightly )?{_TEST} (?:find|say|show|turn up)(?: anything)?|"
                  rf"(?:show me|what (?:are|were)) (?:the |your )?(?:results? of (?:your|the) {_TEST}|{_TEST} results?)|(?:what(?:'s| is)|which (?:of your )?(?:features|abilities) (?:are|is)) (?:broken|not working) (?:in|with) (?:you|yourself)|"
                  r"which (?:of your )?(?:features|abilities) (?:are broken|don't work|aren't working)|what(?:'s| is) broken in you")


def _low() -> dict:
    """How the copy is started: behind everything else, with no window."""
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "IDLE_PRIORITY_CLASS", 0)}


class SelfTest:
    def __init__(self, raw: dict, bench, folder: Path, *, features=(), path: Path | None = None, user: str = "sir", version=lambda: "", trials=TRIALS, awake=None, root: Path | None = None, now=datetime.now):
        """raw: the running config, read each time. bench(folder): what a try works with. folder: for what he makes on the way, which is wiped. features: guide.py's."""
        self.raw, self.bench, self.folder, self.path, self.user, self.version, self.trials, self.now = raw, bench, folder, path, user, version, trials, now
        self.features = {f.key: f for f in features}
        self.awake, self.root = awake, root or Path(__file__).resolve().parent.parent
        self.idle = lambda: 0.0             # seconds nobody has touched the computer; this and the next five are set by main
        self.engaged = lambda: True         # whether he, or a game, is in the middle of something
        self.plugged = lambda: False
        self.good_moment = lambda: False    # whether he may speak
        self.say = lambda text, card: False  # whether it was said
        self.log = lambda **what: None
        self.switch = lambda on: None       # keeps the setting, set by Brain
        self.fault = None                   # fault(error, traceback): has fixes.py look at an error in his own code. None if it can't
        self.card: dict | None = None       # what goes with the last answer
        self.last: dict = {}                # the last test that got to its end: see _finish
        self.told: dict[str, str] = {}      # when each trouble was last brought up
        self.night, self._said_for = "", ""  # the last night there was one, and the last version he said was in order
        self._part: dict | None = None      # the one he is in the middle of
        self._asked = False
        self._news: tuple[str, list[str]] | None = None
        self._next, self._say_at = now() + SETTLE, now()
        self._copy: subprocess.Popen | None = None
        self._at_it = self._enough = False  # in the middle of one, and told to stop it
        self._failed = 0                    # how often one ended in an error tonight
        self._hung: dict[str, threading.Thread] = {}  # tries that never ended, by their key
        self._stop, self._wake, self._lock = threading.Event(), threading.Event(), threading.RLock()
        self._load()

    # ---------- what is remembered ----------
    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.last, self.told = dict(d.get("last") or {}), {str(k): str(v) for k, v in (d.get("told") or {}).items()}
            self.night, self._said_for = str(d.get("night") or ""), str(d.get("said_for") or "")
            if self.on and d.get("to_say"):  # he was closed before he could say so
                self._news = str(d["to_say"][0]), list(map(str, d["to_say"][1]))
        except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError) as e:
            print(f"[self-test] starting afresh: {e.__class__.__name__}")

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps({"night": self.night, "said_for": self._said_for, "told": self.told, "to_say": self._news, "last": self.last}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"[self-test] {e}")

    # ---------- when ----------
    @property
    def on(self) -> bool:
        return bool((self.raw.get("self_test") or {}).get("enabled", True))

    def _late(self) -> bool:
        from .headsup import _clock

        quiet = self.raw.get("headsup") or {}
        try:
            a, b = _clock(quiet.get("quiet_from", "23:00")), _clock(quiet.get("quiet_until", "07:00"))
        except ValueError:
            a, b = _clock("23:00"), _clock("07:00")
        t = self.now().time()
        return a <= t or t < b if a > b else a <= t < b

    def _tonight(self) -> str:
        """One o'clock belongs to the evening before it."""
        return (self.now() - timedelta(hours=12)).date().isoformat()

    def _due(self) -> bool:
        if self._asked:
            return not self.engaged()
        if not self.on or self.now() < self._next or self.night == self._tonight() or self.engaged() or not self.plugged():
            return False
        return self.idle() >= (ALONE_AT_NIGHT if self._late() else ALONE_BY_DAY)

    def _go_on(self) -> bool:
        """Between two tries: whether there is still nobody he would be in the way of."""
        return not (self._stop.is_set() or self._enough or self.engaged()) and (self._asked or self.on and self.idle() >= BACK and self.plugged())

    def busy(self) -> bool:
        return self._at_it or self._asked

    # ---------- trying ----------
    def step(self):
        if self._due():
            self._at_it = True
            if self.awake:
                self.awake.on()
            try:
                self._test()
            finally:
                if self.awake:
                    self.awake.off()
                self._wipe()
                if self._enough:
                    self.night, self._part, self._asked, self._enough = self._tonight(), None, False, False
                self._at_it = False
        with self._lock:
            news = self._news
        if news and self.now() >= self._say_at and self.good_moment():
            if self.say(news[0], self._card()) is False:  # somebody else was talking, or it was kept for later
                self._say_at = self.now() + timedelta(minutes=5)
                return
            with self._lock:
                self._news = None
                self.told.update(dict.fromkeys(news[1], self.now().isoformat(timespec="seconds")))
                self._save()

    def _wipe(self):
        shutil.rmtree(self.folder, ignore_errors=True)  # a program that only just ended may still hold a file: the next time gets it

    def _test(self):
        """One test, in as many goes as it takes. What was already tried tonight isn't tried again."""
        asked, tonight, version = self._asked, self._tonight(), self.version()
        if self._part is None or self._part["night"] != tonight or self._part["version"] != version or asked and not self._part["asked"]:
            self._part = {"night": tonight, "version": version, "asked": asked, "tried": {}, "copy": {"next": 0, "rows": [], "stuck": 0}, "again": {}}
        part = self._part
        self._wipe()
        there = online.reachable()
        for t in self.trials:
            if t.key in part["tried"]:
                continue
            if not self._go_on():
                return self._put_off()
            part["tried"][t.key] = self._try(t, there)
        if not self._rehearse(part["copy"]):
            return self._put_off()
        for t in self.trials:  # what failed gets a second go, by now some minutes later
            if part["tried"][t.key]["how"] == "broken" and t.key not in part["again"] and not (t.key in self._hung and self._hung[t.key].is_alive()):
                if not self._go_on():
                    return self._put_off()
                part["again"][t.key] = again = self._try(t, there)
                if again["how"] != "unsure":
                    part["tried"][t.key] = again
        self._finish(part)

    def _put_off(self):
        self._next = self.now() + AGAIN

    def _new_place(self, name: str) -> Path:
        """A folder that wasn't used before. Not named after the clock: on Windows it can stand still for 15 ms, and a second try is sooner than that."""
        return self.folder / f"{name}-{uuid.uuid4().hex[:12]}"

    def _try(self, t: Trial, there: bool) -> dict:
        from .actions.pc import ActionError
        from .mac import NotAllowed
        from .own_chrome import ChromeError

        if t.online and not there:
            return {"how": "unsure", "why": "there was no internet"}
        if t.key in self._hung and self._hung[t.key].is_alive():
            return {"how": "unsure", "why": "the last try still hasn't ended"}
        place, out = self._new_place(t.key), {}

        def go():
            try:
                place.mkdir(parents=True)
                t.run(self.bench(place))
                out.update(how="works")
            except NotHere as e:
                out.update(how="not here", why=str(e))
            except Unsure as e:
                out.update(how="unsure", why=str(e))
            except Broken as e:
                out.update(how="broken", why=str(e))
            except NotAllowed:
                out.update(how="not here", why="macOS hasn't given me permission for it")
            except ImportError as e:
                out.update(how="broken", why=f"needs a part that isn't installed ({e.name or 'unnamed'})")
            except urllib.error.HTTPError as e:
                moved = e.code in (400, 404, 405, 410)
                out.update(how="broken" if moved else "unsure", why=f"isn't there any more, says the site ({e.code})" if moved else "the site was busy")
            except OSError as e:  # the internet, the disk or another program: nothing of his own
                print(f"[self-test] {t.key}: {e.__class__.__name__}")
                out.update(how="unsure" if t.online else "broken", why="nothing answered" if t.online else f"was refused by the computer ({e.__class__.__name__})")
            except Exception as e:
                known = getattr(e, "kind", None) is not None or isinstance(e, (ActionError, ChromeError))  # it was raised on purpose. What it says may be about something of the user's
                out.update(how="broken", why="was refused by the app behind it" if known else f"ends in an error of mine ({type(e).__name__})")
                if not known:
                    out["fault"] = f"{type(e).__name__}: {e}", "".join(traceback.format_exception(e))
        worker = threading.Thread(target=go, name=f"self-test {t.key}", daemon=True)
        worker.start()
        worker.join(t.seconds)
        if worker.is_alive():
            self._hung[t.key] = worker
            if t.online:
                return {"how": "unsure", "why": "it took too long to answer"}
            return {"how": "broken", "why": "never came to an end"}
        if fault := out.pop("fault", None):
            self._to_fix(*fault)
        return out

    def _to_fix(self, error: str, trace: str):
        if self.fault:
            try:
                self.fault(error, trace)
            except Exception as e:
                print(f"[self-test] {e.__class__.__name__}")

    def _rehearse(self, copy: dict) -> bool:
        """Ask the copy what it wasn't asked yet. False: somebody is back, so the rest is for later."""
        if copy.get("over") or copy.get("unmade"):
            return True
        until = time.monotonic() + REHEARSAL_MINUTES * 60
        while True:
            if not self._go_on():
                return False
            place = self._new_place("copy")  # on Windows the last one can't always be cleared at once
            place.mkdir(parents=True)
            put_settings(self.raw, place)
            code = self._ask_copy(place, copy, until)
            if code is None:
                return False
            if copy.get("over"):
                return True
            if code != STUCK:
                copy.setdefault("unmade", "it ended early")
                return True
            copy["stuck"] += 1
            if copy["stuck"] >= MOST_STUCK:
                copy["unmade"] = "too much of it never ended"
                return True

    def _ask_copy(self, place: Path, copy: dict, until: float) -> int | None:
        """One run of the copy. Its exit code, or None if it was stopped as somebody is back."""
        env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASSW", k, re.I)}
        self._copy = p = subprocess.Popen([sys.executable, "-m", "jarvis.rehearsal", str(place), str(copy["next"])], cwd=self.root, env=env,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", **_low())
        gone = threading.Event()

        def watch():
            while not gone.wait(2):
                if not self._go_on() or time.monotonic() > until:
                    p.kill()
                    return
        threading.Thread(target=watch, name="self-test watch", daemon=True).start()
        try:
            with p:
                for line in p.stdout:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if "traceback" in row:
                        copy["unmade"] = f"it couldn't be put together ({row.get('error', '').partition(':')[0]})"
                        print(f"[self-test] the copy: {without_words(str(row.get('error', '')), row['traceback'])[-1500:]}")
                    elif row.get("over"):
                        copy["over"] = True
                    elif "n" in row:
                        copy["next"] = row["n"] + 1
                        if row.get("where"):
                            print(f"[self-test] the copy got stuck: {row['key']} at {row['where']}")
                        copy["rows"].append({k: row.get(k) for k in ("key", "how", "errors")})
            if time.monotonic() > until and not copy.get("over"):
                copy["unmade"] = "it took too long"
                return 1
            return None if not self._go_on() and not copy.get("over") else p.returncode
        finally:
            gone.set()
            self._copy = None

    # ---------- what came of it ----------
    def _finish(self, part: dict):
        rows, copy = part["copy"]["rows"], part["copy"]
        wrong = {t.key: {"name": t.name, "why": part["tried"][t.key]["why"]} for t in self.trials if part["tried"][t.key]["how"] == "broken"}
        said = [r for r in rows if r["how"] != "not here"]
        came = [r for r in said if r["how"] != "held"]
        why_not = copy.get("unmade") or ("" if said and len(came) >= ENOUGH * len(said) else "too little of it got to its end")
        rehearsed = sorted({r["key"] for r in came if r["how"] in ("answered", "model")} - {r["key"] for r in came if r["how"] in ("failed", "stuck")})
        if not why_not:
            for r in came:
                f = self.features.get(r["key"])
                if f is None or r["how"] not in ("failed", "stuck") or f"asked {f.key}" in wrong:
                    continue
                kind = (r["errors"] or [{}])[0].get("error", "").partition(":")[0]
                wrong[f"asked {f.key}"] = {"name": f"asking me to {f.can}", "why": "never came to an end" if r["how"] == "stuck" else f"ends in an error of mine ({kind})"}
            for error, trace in dict.fromkeys((e["error"], e["traceback"]) for r in came for e in r["errors"] or ()):
                self._to_fix(error, trace)
        asked = part["asked"] or self._asked  # asked for while he was at it anyway
        done = part["version"] + (" in part" if why_not else "")
        with self._lock:
            self._news = None  # what he couldn't say yet of the last one is out of date, and what is still so comes again
            better = [k for k in self.told if k not in wrong and part["tried"].get(k, {"how": "works"})["how"] == "works" and (not k.startswith("asked ") or k[6:] in rehearsed and not why_not)]
            names = {k: (self.last.get("wrong") or {}).get(k, {}).get("name") for k in better}
            for k in better:
                del self.told[k]
            self.last = {"at": self.now().isoformat(timespec="minutes"), "version": part["version"], "wrong": wrong,
                         "works": [t.name for t in self.trials if part["tried"][t.key]["how"] == "works"],
                         "not": {t.name: [part["tried"][t.key]["how"], part["tried"][t.key].get("why", "")] for t in self.trials if part["tried"][t.key]["how"] in ("unsure", "not here")},
                         "rehearsed": [] if why_not else rehearsed, "asked": 0 if why_not else len([r for r in came if r["how"] in ("answered", "model")]), "no_copy": why_not}
            new = [k for k in wrong if asked or self._not_lately(k)]
            back = [n for n in names.values() if n]
            if new or back:
                self._news = self._words(new, back, asked), new
            elif asked or not wrong and self._said_for not in (done, part["version"]):
                self._news = self._fine(asked, first=self._said_for.partition(" ")[0] != part["version"]), []
            if not wrong and self._said_for != part["version"]:
                self._said_for = done
            self.night, self._part, self._asked, self._failed = part["night"], None, False, 0
            self._save()
        self.log(broken=sorted(wrong), works=len(self.last["works"]), asked=self.last["asked"], no_copy=why_not)

    def _not_lately(self, key: str) -> bool:
        try:
            return self.now() - datetime.fromisoformat(self.told[key]) >= REMIND
        except (KeyError, ValueError):
            return True

    def _words(self, new: list[str], back: list[str], asked: bool) -> str:
        wrong = [self.last["wrong"][k] for k in new]
        said = [f"I've tried myself out, {self.user}." if asked else f"I tried myself out while you were away, {self.user}."]
        if wrong:
            few = [f"{w['name']} {w['why'].partition(' (')[0]}" for w in wrong[:3]]
            said.append(f"{'One thing is' if len(wrong) == 1 else f'{len(wrong)} things are'} broken: {_and(few) if len(wrong) <= 3 else ', '.join(few) + f', and {len(wrong) - 3} more'}.")
        if back:
            said.append(f"{_begin(_and(back[:3]))} {'works' if len(back) == 1 else 'work'} again.")
        if wrong:
            said.append("It's all on my display.")
        return " ".join(said)

    def _fine(self, asked: bool, first: bool) -> str:
        d = self.last
        copied = f" and answered {_many(d['asked'], 'request')} in a sealed copy of me" if d["asked"] else ""
        when = f"I've tried myself out, {self.user}" if asked else f"I tried myself out on my new version, {self.user}" if first and self._said_for else f"I tried myself out while you were away, {self.user}"
        return f"{when}. {_many(len(d['works']), 'thing')} worked for real{copied}, and I found nothing broken.{self._half()}"

    def _half(self) -> str:
        return " But the sealed copy of me that I ask everything else didn't run, so that's only part of it." if self.last.get("no_copy") else ""

    def troubles(self) -> list[str]:
        """For "is everything working?"."""
        with self._lock:
            return [_begin(f"{w['name']} {w['why'].partition(' (')[0]}") for w in (self.last.get("wrong") or {}).values()][:5]

    def _card(self) -> dict | None:
        d = self.last
        if not d:
            return None
        out = []
        if d["wrong"]:
            out.append("## Broken\n" + "\n".join(f"- **{_begin(w['name'])}** {w['why']}" for w in d["wrong"].values()))
        out.append("## Worked for real\n" + (_begin(", ".join(d["works"])) + "." if d["works"] else "Nothing."))
        if d["no_copy"]:
            out.append(f"## Asked in a sealed copy of me\nThat couldn't be done: {d['no_copy']}.")
        else:
            out.append(f"## Asked in a sealed copy of me\n{d['asked']} requests about {len(d['rehearsed'])} of the {len(self.features)} things I can do. My own code got through them, which doesn't show whether the apps behind them play along.")
        for how, title in (("unsure", "Couldn't be tried this time"), ("not here", "Not on this computer, or not set up")):
            if rows := [(n, why) for n, (h, why) in d["not"].items() if h == how]:
                out.append(f"## {title}\n" + "\n".join(f"- {_begin(n)}: {why}" for n, why in rows))
        out.append(f"## What I never try by myself\n{_begin(NEVER)}.")
        at = datetime.fromisoformat(d["at"])
        return {"title": f"My self-test, {at.day} {at:%B} {at:%H:%M}", "text": "\n\n".join(out), "kind": "note"}

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about this, else None. text: tidied, in small letters. What goes with it is in self.card."""
        self.card = None
        if _OFF.fullmatch(text) and self.busy() and not re.search(r"night|\bmore\b|anymore|sleep|\boff\b", text):  # this one, and not all of them
            self._enough = True
            if not self._at_it:
                self._asked = self._enough = False
            return f"I've stopped, {self.user}."
        if _OFF.fullmatch(text):
            self.switch(False)
            return f"I won't try myself out at night any more, {self.user}. You can still say \"test yourself\"."
        if _ON.fullmatch(text):
            self.switch(True)
            return f"I'll try myself out each night while nobody is here, {self.user}, and tell you what's broken. Nothing gets sent or played."
        if _HOW.fullmatch(text):
            if not self.last:
                return f"There hasn't been one yet, {self.user}. Say \"test yourself\" and I'll do one now."
            self.card = self._card()
            with self._lock:
                self._news = None  # they have heard it now
                self.told.update({k: self.now().isoformat(timespec="seconds") for k in self.last["wrong"] if k not in self.told})
                self._save()
            wrong = self.troubles()
            more = len(self.last["wrong"]) - 3
            return f"{'. '.join(wrong[:3])}." + (f" And {more} more, on my display." if more > 0 else "") if wrong else f"{_many(len(self.last['works']), 'thing')} worked for real, {self.user}, and I found nothing broken.{self._half()}"
        if _NOW.fullmatch(text):
            if self._asked:
                return f"I'm still at it, {self.user}."
            self._asked = True
            self._wake.set()
            return f"I'll go through what I can do, {self.user}, with nothing sent and nothing played. That takes a few minutes, and I'll tell you then."
        return None

    def run(self, every: float = 30):
        """For ever, on a thread of its own."""
        while not self._stop.is_set():
            self._wake.wait(every if not self._news else 5)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.step()
            except Exception as e:
                print(f"[self-test] {e.__class__.__name__}")
                self._to_fix(f"{type(e).__name__}: {e}", "".join(traceback.format_exception(e)))
                self._failed += 1
                if self._asked or self._failed > 1:  # no more of it tonight
                    if self._asked:
                        self._news = f"I couldn't finish trying myself out, {self.user}. {failures.caught(e)}", []
                    self.night, self._part, self._asked, self._failed = self._tonight(), None, False, 0
                self._put_off()

    def close(self):
        self._stop.set()
        self._wake.set()
        if p := self._copy:
            p.kill()


def _many(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def _begin(sentence: str) -> str:
    return sentence[:1].upper() + sentence[1:]


def make_self_test(cfg, brain) -> SelfTest:
    from .guide import FEATURES
    from .lessons import Awake
    from .updates import running

    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    it = SelfTest(cfg.raw, None, workspace / "self_test", features=FEATURES, path=workspace / ".jarvis_self_test.json", user=str(cfg.raw.get("user_name", "sir")), version=lambda: running() or "", awake=Awake())
    it.voice = {}  # speaker, hear and wake, set by main
    it.bench = lambda folder: Bench(brain, folder, **it.voice)
    return it
