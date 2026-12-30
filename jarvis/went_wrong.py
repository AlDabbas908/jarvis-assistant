"""“What did you get wrong this week?” A fresh look at the records already here.

Read only. No model, replay of a request, or report. Only a fixed description, a count and
possibly a recipient's first name go on the card. A later success has to match the failure.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .request_words import after_preface
from . import failures
from . import abilities, suggestions
from .conversation import unkept
from .convlog import FORGOTTEN
from .reminders import tidy
from .recovery import Recovery

_LAST = re.compile(r"(?:so )?(?:what went wrong|why (?:didn't|didnt|did not) (?:this|that|it) work|"
                   r"why did (?:this|that|it) (?:fail|not work))(?: just now| then)?")
RECENT = 600  # seconds for which "why didn't it work?" is about his own last failure
_ASK = re.compile(r"(?:what (?:went wrong|did you (?:get|do) wrong|have you (?:got|gotten|done) wrong|mistakes did you make)"
                  r"|(?:show me|list) your (?:mistakes|failures)) (today|this week)")
_PRIVATE = ("guest", "guest_mode", "off_record", "off_the_record", "unkept", "private", "not_for_me", "kept_back")
_OMIT = ("last_failure", "show", "live_show", "suggestion", "went_wrong", "dictation", "lesson", "interpreting", "discord_call", "guest")
_OTHER_TALK = ("quiz", "leave", "debate", "presenting", "partner", "council", "chess", "flashcards")
_APPS = {"outlook": "Outlook", "whatsapp": "WhatsApp", "toddle": "Toddle", "email": "your email",
         "spotify": "Spotify", "chatgpt": "ChatGPT", "claude": "Claude"}
_JOBS = {"research": "research", "legion": "a team research job", "skill": "a skill", "plugin": "a plugin",
         "errand": "an errand", "vault": "a vault", "file": "a file", "design": "a design", "tool": "an app",
         "episode": "a podcast", "palace": "a memory palace", "replay": "a replay", "reel": "a highlights reel",
         "deal": "a price search", "setup": "setting up a computer", "scam": "a scam check", "edit": "a media edit"}


def _private(row) -> bool:
    if isinstance(row, dict):
        return (any(row.get(k) for k in _PRIVATE) or row.get("kept") is False
                or row.get("source") in ("guest", "visitor", "call") or row.get("mode") in ("guest", "off_record", "off_the_record")
                or any(_private(v) for v in row.values()))
    if isinstance(row, list):
        return any(_private(v) for v in row)
    return isinstance(row, str) and (FORGOTTEN in row or "(left out of the log)" in row or any(c in row for c in "\ue000\ue001\ue002\ue003"))


def _time(value):
    try:
        at = datetime.fromtimestamp(value) if isinstance(value, (int, float)) else value
        if not isinstance(at, datetime):
            at = datetime.fromisoformat(at)
        return at.astimezone().replace(tzinfo=None) if at.tzinfo else at
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _recipient(name):
    # Only a simple name in the recipient field. Never parse a message, an address or an error for one.
    if isinstance(name, str) and re.fullmatch(r"[A-Z][a-z]{1,23}(?: [A-Z][a-z]{1,23})?", name):
        return name.split()[0]
    return ""


def _action(tool, who):
    if tool in ("message", "whatsapp_send", "email_send"):
        what = "An email" if tool == "email_send" else "A message"
        return what + (f" to {who}" if who else "") + " failed", "mail" if tool == "email_send" else "message"
    if tool.startswith("email_"):
        return "I couldn't work with your email", "mail"
    if tool.startswith("calendar"):
        return "I couldn't use your calendar", "mail"
    return {
        "whatsapp_read": ("I couldn't check WhatsApp", "message"),
        "reminder": ("I couldn't set a reminder", "timers"),
        "open": ("I couldn't open an app", "apps"),
        "open_file": ("I couldn't open a file", "file"),
        "file_job": ("I couldn't finish a file", "file"),
        "use_screen": ("I couldn't finish on screen", "job"),
        "play_music": ("I couldn't play music", "spotify"),
        "school": ("I couldn't check your schoolwork", "toddle"),
        "hand_in": ("I couldn't hand in work", "toddle"),
    }.get(tool, ("I couldn't finish a step", "job"))


@dataclass
class Problem:
    what: str
    help: str
    weight: int
    last: datetime
    count: int = 0
    fixed: str = ""
    # Only used during this look. Don't claim an entire group recovered on one unrelated success.
    outstanding: dict = field(default_factory=dict)
    note: str = ""
    minimum: bool = False

    def line(self):
        how_often = "once" if self.count == 1 else "twice" if self.count == 2 else f"{self.count} times"
        if self.minimum:
            how_often = "at least " + how_often
        return f"{self.what}, {how_often}. {self.fixed or self.note}".rstrip()


class Review:
    def __init__(self, brain, when):
        self.brain, self.now = brain, brain.deeds.now()
        self.since = brain.deeds.since(when, self.now)
        self.problems: dict[str, Problem] = {}
        self.incomplete = False
        self.last = None
        self.learned = []
        self.checks = set()
        self.omitted, self.errors = set(), set()  # seconds, to avoid recovering a private or duplicate event from another record
        self.started = self.stopped = self.back = False

    def during(self, at):
        return at is not None and self.since <= at <= self.now

    def add(self, at, what, help, weight=2, key=None, fixed="", count=1):
        p = self.problems.setdefault(what, Problem(what, help, weight, at))
        p.count += count
        p.last = max(p.last, at)
        if not fixed:
            p.outstanding[key] = at
            p.note = ""
        p.fixed = "" if p.outstanding else fixed
        return p

    def worked(self, at, key, said="It worked later."):
        for p in self.problems.values():
            if key in p.outstanding and at >= p.outstanding[key]:
                del p.outstanding[key]
                if not p.outstanding:
                    p.fixed = said

    def read(self):
        self._history()
        self._other_records()
        self._faults()
        return sorted(self.problems.values(), key=lambda p: (not p.fixed, p.weight, p.count, p.last), reverse=True)

    def _history(self):
        log = self.brain.log
        if not log.enabled:
            return
        try:
            files = log._files()
        except OSError:
            self.incomplete = True
            return
        guest = set()
        for day, _, path in files:
            if not self.since.date() <= day <= self.now.date():
                continue
            try:
                with path.open("rb") as stream:
                    for line in stream:
                        try:
                            e = json.loads(line)
                            if not isinstance(e, dict) or not (at := _time(e.get("ts"))):
                                self.incomplete = True
                                continue
                            session = e.get("session")
                            if session and e.get("event") == "session_start" and _private(e):
                                guest.add(session)
                            if self.during(at):
                                second = at.replace(microsecond=0)
                                if session in guest or _private(e) or e.get("local") in _OMIT:
                                    self.omitted.add(second)
                                    self.last = None
                                    continue
                                if e.get("error") or any(isinstance(s, dict) and s.get("error") for s in e.get("steps") or []):
                                    self.errors.add(second)
                                self._event(at, e)
                        except (ValueError, TypeError, RecursionError, OverflowError):
                            self.incomplete = True  # even the last line may still be being written
            except OSError:
                self.incomplete = True

    def _event(self, at, e):
        kind = e.get("event")
        if kind == "exchange":
            self._exchange(at, e)
        elif kind == "correction" and e.get("what") == "learned":
            self._learned(at)
        elif kind == "morning_check" and isinstance(e.get("broken"), list):
            broken = set(e["broken"]) & _APPS.keys()
            for app in self.checks - broken:
                self.worked(at, app)
            for app in broken:
                self._broken(at, app)
        elif kind == "reminder" and (e.get("late") or (e.get("why") == "a timer or reminder came due"
                                                       and str(e.get("text")).startswith("While I was away,"))):
            text = str(e.get("text"))
            bell = "an alarm" if "your alarm was due," in text else "a reminder" if "I was to remind you:" in text else "a timer" if "timer ran out," in text else "a reminder"
            self.add(at, f"I was late with {bell}", "timers", 4)
        elif kind == "microphone":
            if e.get("there") is False or e.get("silent") and not e.get("on_and_off"):
                self.add(at, "I lost the microphone" if e.get("there") is False else "I got silence from the microphone", "mic", 3,
                         "missing" if e.get("there") is False else "silent")
            elif e.get("there") or e.get("silent") is False:
                self.worked(at, "missing" if e.get("there") else "silent", "It came back later.")
        elif (kind == "heard" and e.get("note") in ("nothing recognisable", "an unclear answer")) or (kind == "transcribe" and e.get("error")):
            self.add(at, "I couldn't make out what you said", "mic")
        elif kind in ("startup_failed", "crash"):
            self.add(at, "I couldn't start" if kind == "startup_failed" else "I crashed", "restart", 5)
            self.stopped = True
        elif kind in ("came_back", "missing_session_end"):
            # One exit can leave all three records: crash, came_back, missing_session_end.
            if not self.stopped and not self.back:
                self.add(at, "I stopped unexpectedly", "restart", 5)
            self.back = True
        elif kind == "session_start":
            if self.back or self.stopped:
                for what in ("I crashed", "I stopped unexpectedly", "I couldn't start"):
                    if what in self.problems:
                        self.problems[what].note = "I restarted afterwards."
            elif self.started:
                self.add(at, "I started again", "restart", 1)
            self.started, self.stopped, self.back, self.last = True, False, False, None
        elif kind == "session_end":
            self.started = True
        elif e.get("error") and kind not in ("discord", "interpreting", "friends", "walkie"):
            self.add(at, "I hit an error in the background", "job")

    def _exchange(self, at, e):
        if e.get("source") == "schedule":  # the job itself has its outcome
            return
        text, reply = str(e.get("text") or ""), str(e.get("reply") or "")
        steps = [s for s in e.get("steps") or [] if isinstance(s, dict)]
        failed = False
        for s in steps:
            tool = str(s.get("tool") or "")
            key = tuple(str(s.get(k) or "") for k in ("tool", "target", "to", "text"))
            if s.get("error") or s.get("result") in ("failed", "error", "gave_up"):
                failed = True
                what, help = _action(tool, _recipient(s.get("to")))
                self.add(at, what, help, 4 if tool in ("message", "email_send", "hand_in") else 3, key)
            elif s.get("result") in ("done", "data"):
                if tool and any(key[1:]):
                    self.worked(at, key)

        previous, self.last = self.last, None
        if not failed:
            if e.get("error"):
                what = {"timeout": "I ran out of time answering", "login": "I couldn't answer because I was signed out",
                        "offline": "I couldn't answer while offline"}.get(e.get("error_kind"), "I hit an error answering you")
                self.add(at, what, "offline" if e.get("error_kind") == "offline" else "apps", 3, ("answer", text))
                if not e.get("error_kind"):
                    self.problems[what].note = "I don't know why."
            elif e.get("left") or e.get("gave_up"):
                self.add(at, "I left a request unfinished", "job")
            elif reply and e.get("retry_of") and not abilities.denies(reply) and all(s.get("result") in ("done", "data") for s in steps):
                self.worked(at, ("answer", e["retry_of"]))
        if e.get("local") in _OTHER_TALK:
            return
        if e.get("learned_name"):
            self.add(at, "I got a name wrong", "mic", fixed="I've learned the name.")
        elif not steps and not e.get("error") and not e.get("left") and not e.get("retry_of"):
            if e.get("local") == "correction" and self.learned and at - self.learned[-1] < timedelta(minutes=2):
                return
            if suggestions.complained(text, worked=False):
                self.add(at, "You corrected me or complained about an answer", "correction")
            elif not e.get("local"):
                if e.get("asked_again") or previous and suggestions.asked_again(text[:500], previous, at.timestamp()):
                    self.add(at, "You asked me the same thing again", "correction")
                elif abilities.denies(reply) or re.match(r"i couldn't ", reply.lower().replace("’", "'")):
                    self.add(at, "I said I couldn't do what you asked", "job")
                self.last = suggestions.Exchange(at.timestamp(), {"text": text[:500]})

    def _learned(self, at):
        self.learned.append(at)
        self.add(at, "You corrected me", "correction", fixed="I learned the correction.")

    def _broken(self, at, app):
        self.checks.add(app)
        self.add(at, f"I couldn't use {_APPS[app]}", app, 3, app)

    def _visible(self, at):
        return self.during(at) and at.replace(microsecond=0) not in self.omitted

    def _faults(self):
        """A fault has first, last and an all-time count. Never assign an older week's total to this one.
        The debug log and job queues normally have the individual errors, including more useful context."""
        fixes = self.brain.fixes
        if not fixes:
            return
        for fault in list(fixes.faults.items):
            last, first = _time(fault.get("last")), _time(fault.get("first"))
            if not self._visible(last) or _private(fault):
                continue
            if any(abs(last - t) <= timedelta(seconds=1) for t in self.errors):
                continue
            times = fault.get("times")
            if not isinstance(times, int) or times < 1:
                continue
            if first and any(first <= t <= last for t in self.omitted):
                continue
            whole = self.during(first) or times == 1
            code = fault.get("code") if isinstance(fault.get("code"), str) else None
            problem = self.add(last, "I hit an error in my code", "code", 3, key=code, count=times if whole else 1)
            problem.minimum |= not whole
            for job in list(fixes.jobs):
                if code and job.get("state") == "in" and not _private(job) and (job.get("fault") or {}).get("code") == code:
                    put_in = _time(job.get("put_in"))
                    if self._visible(put_in) and put_in > last:
                        self.worked(put_in, code, "I put a fix in later.")

    def _other_records(self):
        b = self.brain
        if b.morning:
            for app in _APPS:
                told = _time(b.morning.told.get(app))
                if app in b.morning.broken and app not in self.checks and self._visible(told):
                    self._broken(told, app)
                if self._visible(ok := _time(b.morning.worked.get(app))):
                    self.worked(ok, app)
        if b.corrections:
            for c in list(b.corrections.items):
                if self._visible(at := _time(c.at)) and not _private(vars(c)) and not any(abs(t - at) < timedelta(seconds=1) for t in self.learned):
                    self._learned(at)
        self._jobs()
        if b.later:
            for item in list(b.later.items):
                if item.mine and self._visible(at := _time(item.tried)) and not _private(vars(item)):
                    self.add(at, *_action("email_send" if item.app == "email" else "message", _recipient(item.who)), 4)
        for d in list(b.deeds.items):
            if d.undone or not self._visible(at := _time(d.at)) or _private(vars(d)):
                continue
            # The deed has no body. A later send to that person is never proof of delivery.
            message = re.fullmatch(r"sent (.+?) a message on (WhatsApp|Discord)(?: you had set for later)?", d.did)
            email = re.fullmatch(r"sent an email to (.+?)(?: about .*)?", d.did)
            if match := message or email:
                tool, app = ("message", message[2].lower()) if message else ("email_send", "")
                what, _ = _action(tool, _recipient(match[1]))
                p = self.problems.get(what)
                if p and at > p.last and any(key and key[:3] == (tool, app, match[1]) for key in p.outstanding):
                    p.note = "I sent a message there later." if message else "I sent an email there later."

    def _jobs(self):
        b, seen = self.brain, set()
        for kind, owner in b.helpers._sources():
            if kind not in _JOBS or owner is None:
                continue
            for j in list(getattr(owner, "jobs", [])):
                if not isinstance(j, dict) or j.get("state") not in ("done", "failed") or not self.during(at := _time(j.get("ended"))):
                    continue
                partial = kind == "errand" and any(part.get("state") == "stuck" for part in j.get("parts") or [] if isinstance(part, dict))
                failed = partial or j["state"] == "failed"
                by = j.get("by") if isinstance(j.get("by"), str) else None
                if failed:
                    seen.add(by)
                    self.errors.add(at.replace(microsecond=0))
                if not self._visible(at) or _private(j):
                    continue
                key = ("job", kind, by) if by else None
                if failed:
                    self.add(at, f"I couldn't finish {_JOBS[kind]}", "job", 4, key)
                elif key:
                    self.worked(at, key)
        if b.one_jobs:
            for item in list(b.one_jobs.items):
                if item.state not in ("failed", "missed") or item.id in seen or _private(vars(item)):
                    continue
                if self._visible(at := _time(item.ended or item.due)):
                    self.errors.add(at.replace(microsecond=0))
                    self.add(at, "I missed a scheduled job" if item.state == "missed" else "A scheduled job failed", "job", 4)


# A yes is always to a specific local step. Never run a failed request from the log:
# it could be a send that actually went through, or words somebody else wrote.
_HELP = {
    "message": ("Check the chat before trying again.", "show you the messaging settings", "apps"),
    "mail": ("Check Sent and Drafts before trying again.", "explain how to check your mail connection", ""),
    "outlook": ("Open Outlook and check whether it's offline.", "explain how to reconnect Outlook", ""),
    "email": ("Check your email sign-in.", "explain how to sign in again", ""),
    "whatsapp": ("Check Linked Devices in WhatsApp.", "explain how to link WhatsApp again", ""),
    "spotify": ("Check your Spotify sign-in.", "explain how to check Spotify", ""),
    "offline": ("Check the connection before trying again.", "show you what to check while offline", ""),
    "toddle": ("Check your Toddle sign-in.", "show you the Toddle settings", "apps"),
    "apps": ("Check which apps and models are on.", "open Apps and models", "apps"),
    "mic": ("Check which microphone I'm using.", "open my sound settings", "sound"),
    "restart": ("Check whether I can restart after an error.", "show you my startup settings", "about"),
    "timers": ("Check what's still due.", "show you the timers and reminders still set", "timers"),
    "correction": ("Tell me what to do differently next time.", "show you how to correct me", ""),
    "code": ("Check whether I already have a fix.", "explain how to review a fix", ""),
    "job": ("Check what finished before trying again.", "show you how to check for unfinished work", ""),
    "file": ("Check the file is still there and has finished saving.", "show you how to find the file", ""),
}
_STEPS = {
    "spotify": "Open Spotify and check you're signed in. If it's in Offline Mode, switch that off, then ask me to play the song again.",
    "offline": "Check Wi-Fi or the network cable. When you're online again, check what finished before asking me to try again.",
    "mail": "Check Sent and Drafts first. Open your mailbox, sign in if asked and check that it can load new mail.",
    "outlook": "Open Outlook. If it says Working Offline, turn off Work Offline under Send/Receive. If it asks you to sign in, do that in Outlook.",
    "email": "Say “check my email” to open your mailbox. If you're signed out, sign in there yourself.",
    "whatsapp": "Say “any new WhatsApps?” If there's a code, open Linked Devices in WhatsApp on your phone and scan the code.",
    "correction": "Say what I should do differently, for example “stop showing me that”. Say “what have I corrected?” to review what I've learned.",
    "job": "Say “what did you do today?” to check what finished. Check Sent before repeating a send. Ask again for just the part that's missing.",
    "code": "If I have a fix ready, say “show me your fix” to see what changed and what I tested. You can also report it the usual way.",
    "file": "Open the folder where you saved it. Check the name and extension, then ask me to open the file by its full name.",
}
_NUMBER = re.compile(r"help with mistake (?:number )?(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten)")


class WentWrong:
    """The help for each number on the card and one short-lived explanation."""
    def __init__(self, brain):
        self.brain, self.choices = brain, []
        self.last, self.at = None, 0.0

    def remember(self, problem):
        if not problem or getattr(getattr(self.brain, "record", None), "on", False):
            return
        if self._here():
            self.last, self.at = problem, time.monotonic()

    def explain(self, text):
        if not re.search(r"\b(?:work|wrong|fail)\b", text, re.I) or not _LAST.fullmatch(tidy(after_preface(text))):
            return None
        b = self.brain
        if self.brain.history and (not self.last or time.monotonic() - self.at > RECENT):
            return None  # about their bread, or whatever else they were talking about
        if b._mid_something() or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self._here():
            return self._line(("private", "", ""))
        if b.actions:
            b.actions.moved_on()  # a subsequent yes mustn't answer an earlier send
            b.actions.trace = []
        if b.suggestions:
            b.suggestions.decline()
        return self._line(self.last or ("none", "", ""))

    def _line(self, problem):
        language = self.brain.tongues.current
        if language:
            from .failure_words import local

            return local(language.code, problem)
        if problem[0] == "private":
            return failures.PRIVATE
        if problem[0] == "none":
            return failures.NOTHING
        return failures.explain(*problem)

    @staticmethod
    def answering(pending):
        return getattr(getattr(pending, "run", None), "review", False) is True

    def _here(self):
        b = self.brain
        return not (getattr(getattr(b, "guest", None), "on", False) or b._from_elsewhere() or b.perhaps_not_me or b.always_allow.standing_in or b.actions and b.actions._locked()
                    or getattr(b.show_off, "covered", False) or getattr(b.stage, "presenting", False)
                    or getattr(b.stage, "party", False) or b.screen_share and b.screen_share.on)

    def _other_mic(self):
        his = self.brain.sound_devices.his
        current = his.using["mic"]
        if current:
            names = his.connected("mic")
            if len(names) == 2 and current in names:
                other = next(n for n in names if n != current)
                if not his.alike("mic", other):
                    return other
        return ""

    def _offer(self, key):
        b = self.brain
        mic = self._other_mic() if key == "mic" else ""
        _, offer, page = _HELP[key]
        restart = key == "restart" and not (b.cfg.raw.get("always") or {}).get("come_back", True)
        if restart:
            offer = "turn on automatic restarts after an error"
        elif mic:
            offer = "use the other microphone"
        elif page and not b.stage:
            return _HELP[key][0]

        def yes():
            if not self._here():
                return "Please ask me at this computer in private."
            if restart:
                changed = b.settings.change("always.come_back", True)
                return "Automatic restarts after an error are on." if changed["ok"] else "I couldn't turn on automatic restarts."
            if mic:
                if self._other_mic() != mic:
                    return "The microphones have changed. I've left them as they are."
                changed = b.sound_devices.change("voice.microphone", mic)
                return "I've chosen the other microphone." if changed["ok"] else "I couldn't change the microphone."
            if page:
                if page == "timers":
                    b.stage.show("timers", focus=True)
                    return "Here are the timers and reminders."
                b.stage.show_settings(page)
                return "Here are the settings. " + _HELP[key][0]
            if b.stage:
                b.stage.put_up("What to try", unkept(_STEPS[key]), private=True, kind="went_wrong")
            return _STEPS[key]

        yes.review = True
        return b.actions._ask(f"Shall I {offer}?", yes, themselves=True)

    def handle(self, text):
        if not re.search(r"\b(?:wrong|mistakes?|failures)\b", text, re.I):
            return None
        said = tidy(text)
        asked, number = _ASK.fullmatch(said), _NUMBER.fullmatch(said)
        b = self.brain
        if not asked and not (number and self.choices and b.stage and (b.stage.card or {}).get("key") == "went_wrong" and "card" in b.stage.open):
            return None
        if b._mid_something() or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self._here():
            return "I only go through that here at the computer, in private.", None
        if b.suggestions:
            b.suggestions.decline()
        if b.actions:
            b.actions.moved_on()
            b.actions.trace = []
        if number:
            n = number[1]
            i = int(n) if n.isdigit() else "one two three four five six seven eight nine ten".split().index(n) + 1
            if not 1 <= i <= len(self.choices):
                return "There isn't a mistake with that number on the list.", None
            key = self.choices[i - 1]
            return (self._offer(key) if key else "That one was already put right."), None

        when = asked[1]
        review = Review(b, when)
        problems = review.read()
        self.choices = []
        note = " Some of the log was unreadable." if review.incomplete else " The conversation log is off." if not b.log.enabled else ""
        if not problems:
            said = f"I found nothing that went wrong {when} in what I have here.{note}"
            if b.stage:  # replace a previous list, including when speech is muted
                b.stage.put_up(f"What went wrong {when}", unkept(said), kind="went_wrong", key="went_wrong", private=True)
            return said, None

        rows = []
        for i, p in enumerate(problems, 1):
            key = p.help
            if key in ("chatgpt", "claude"):
                advice, key = Recovery._sign_in(_APPS[key]).strip(), "apps"
            else:
                advice = _HELP[key][0]
            rows.append(f"{i}. {p.line()}" + ("" if p.fixed else " " + advice))
            self.choices.append(key if not p.fixed and b.actions else "")
        spoken = " ".join(p.line() for p in problems[:3]) + note
        if len(rows) > 3:
            spoken += " The rest are on your display." if b.stage else f" There are {len(rows) - 3} more."
        if first := next((key for key in self.choices if key), ""):
            if len(rows) > 1 and b.stage:
                rows.append('Say “help with mistake” and its number to choose one.')
            offer = self._offer(first)
            spoken += " " + offer
            if offer.endswith("?"):
                rows.append(offer)
        if note:
            rows.append(note.strip())
        card = {"title": f"What went wrong {when}", "text": unkept("\n\n".join(rows)),
                "kind": "went_wrong", "key": "went_wrong", "private": True}
        return spoken, card
