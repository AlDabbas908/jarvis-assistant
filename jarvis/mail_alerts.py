"""Email heads-ups: "watch for an email from Mr Tamer", and Jarvis says so when one comes.

- Nobody is watched until the user picks them, by voice. While someone is, the inbox is read every minute through
  classic Outlook, which runs with no window (and is started that way if it is closed). Not during a game.
- An email is said once. One read meanwhile isn't said, and one that came while Jarvis was off is, if it's still unread.
  It waits while the user is away, has muted him, is in a quiz or a study session, or has the PC locked.
- Only who wrote is kept in the log; the subject is marked `unkept` (conversation.py), and no model is told it.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .actions.pc import ActionError
from .actions.runner import Action, plain
from .conversation import unkept
from .messages import named

LOOK_EVERY = 60        # seconds
LONGEST_WAIT = 900     # between looks, while Outlook can't be reached
LOOK_BACK = timedelta(days=3)  # emails older than this are no news
JUST_TOLD = 300        # seconds "read it" is still about the email he spoke up about
TEACH = 2              # how often he says how to hear it
KEEP_TOLD = 200        # emails remembered as said

# ---------- understanding ----------
_WHO = r"(?P<who>[\w][\w .,'&@-]{0,60}?)"
_MAIL = r"(?:(?:an? |any |the |some |another |new )*(?:e-?mails?|mails?|repl(?:y|ies)))"
_TELL = r"(?:tell me|let me know|notify me|alert me|warn me|ping me|speak up|say so|give me a (?:heads.?up|shout)|i want to know)"
_WHEN = r"(?:when(?:ever)?|if|as soon as|every ?time|any ?time|each time|the moment|once)"
_WATCH = r"(?:(?:keep |start )?(?:watch|look|listen|check|wait)(?:ing)?(?: out)?|keep an eye(?: out)?|be on the lookout)"
_REST = r"(?: (?:with|about|on|regarding|saying|containing|that|who|for) .+)?"
_ALERTS = r"(?:e-?mail (?:heads.?ups?|alerts?|notifications?|warnings?)|heads.?ups? (?:about|for|on) (?:my )?e-?mails?)"
_ON = [re.compile(p, re.I) for p in (
    rf"{_WATCH} for {_MAIL} from {_WHO}{_REST}",
    rf"{_TELL}(?: straight away| right away)? {_WHEN} (?:i get |there'?s |i have )?{_MAIL} (?:comes?(?: in)?|arrives?)? ?from {_WHO}(?: comes?(?: in)?| arrives?)?{_REST}",
    rf"{_TELL}(?: straight away| right away)? {_WHEN} {_WHO} (?:(?:e-?mails?|e-?mailed)(?: me)?(?: back)?|(?:sends?|sent) (?:me )?{_MAIL}|(?:repl(?:y|ies)|answers?|responds?|writes?)(?: back)?(?: to)? (?:by|on|to my|my|the|that) e-?mail){_REST}",
    rf"{_TELL} about {_MAIL} from {_WHO}",
    rf"(?:turn on|switch on|start|enable|give me|i want) {_ALERTS} (?:for|from|about) {_WHO}",
)]
_OFF = [re.compile(p, re.I) for p in (
    rf"(?:stop|don'?t|do not|quit|no need to) (?:keep )?(?:watch|look|listen|check|wait)(?:ing)?(?: out)? for {_MAIL}(?: from {_WHO})?(?: any ?more)?",
    rf"(?:stop|don'?t|do not|quit|no need to) (?:tell|notify|alert|warn|let)(?:t?ing)? me (?:know )?(?:about {_MAIL} from {_WHO}|{_WHEN} {_WHO.replace('?P<who>', '?P<who2>')} e-?mails?(?: me)?)(?: any ?more)?",
    rf"(?:turn off|switch off|stop|no more|disable|cancel)(?: the| my)? {_ALERTS}(?: (?:for|from|about) {_WHO})?",
)]
_LIST = re.compile(rf"(?:who(?:se e-?mails?)? are you (?:watching|looking out|looking|listening)(?: out)? for(?: e-?mails? from)?(?: (?:on|in|by) (?:e-?mail|outlook))?|"
                   rf"whose e-?mails? (?:do you|are you|will you) (?:tell(?:ing)? me about|watch(?:ing)?(?: for)?)|(?:what|which) {_ALERTS} (?:do i have|are on))", re.I)
_ANYONE = re.compile(r"(?:any ?one|any ?body|every ?one|every ?body|some ?one|some ?body|people)(?: at all| else)?", re.I)
_NOT_WHO = re.compile(r"(?:he|she|they|him|her|them|i|you|we|it|this|that|there|claude|chatgpt|jarvis|the project.*)", re.I)  # a model knows who "he" is


def asked(text: str) -> Action | None:
    """What `text` wants of the email heads-ups, as an Action, or None."""
    said = plain(text.replace("’", "'"))
    if _LIST.fullmatch(said) and re.search(r"mail", said, re.I):
        return Action("email_alerts", text="list")
    for kind, forms in (("off", _OFF), ("on", _ON)):
        for m in filter(None, (rx.fullmatch(said) for rx in forms)):
            d = m.groupdict()
            who = (d.get("who") or d.get("who2") or "").strip(" ,")
            if (who and _NOT_WHO.fullmatch(who)) or (not who and kind == "on"):
                continue
            return Action("email_alerts", who, text=kind)
    return None


def _each(who: str) -> list[str]:
    return [w.strip() for w in re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and|or)\s+", who) if w.strip()]


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


# ---------- doing it ----------
class MailAlerts:
    def __init__(self, outlook, path: Path | None = None, clock=time.time, now=datetime.now):
        """outlook: an Outlook (actions/outlook.py), or anything with its unread_since()."""
        self.outlook, self.path, self.clock, self.now = outlook, path, clock, now
        self.people: list[dict] = []     # {name, since}: whom to speak up for, and from when
        self.told: list[str] = []        # the ids of emails already said
        self.taught = 0
        self.say = None                  # say(text, why), which speaks; set by main
        self.quiet = lambda: False       # true while he should keep it to himself
        self.playing = lambda: False     # true during a game
        self.also = []                   # a Reactions (reactions.py), which waits for emails of its own from the same look
        self.may_start = lambda: True    # false when Outlook shouldn't be started
        self._waiting: list[dict] = []   # emails not said yet, oldest first
        self._reporting = set()          # ids in a welcome being spoken
        self._verified = True
        self._watching = self._verify = self.checking = False
        self.gmail = None  # account and sender of the last Gmail heads-up, for "read it"
        self._last = ("", 0.0)           # whose email was said, and when
        self._lock = threading.RLock()
        self._stop, self._wake = threading.Event(), threading.Event()
        try:
            d = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
            self.people = [{"name": str(p["name"]), "since": datetime.fromisoformat(p["since"])} for p in d.get("people", [])]
            self.told, self.taught = [str(i) for i in d.get("told", [])], int(d.get("taught", 0))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f"(email heads-ups: starting afresh, the file couldn't be read: {e.__class__.__name__})")

    def _save(self):
        """Names and ids only, never what an email says."""
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".tmp")
            new.write_text(json.dumps({"people": [{**p, "since": p["since"].isoformat()} for p in self.people],
                                      "told": self.told[-KEEP_TOLD:], "taught": self.taught}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)
        except OSError as e:
            print(f"(email heads-ups couldn't be saved: {e})")

    # ---------- by voice ----------
    asked = staticmethod(asked)

    def act(self, a: Action) -> str:
        kind, who = a.text.strip().lower() or "on", a.target.strip()
        with self._lock:
            if kind == "list":
                return f"I'm watching for email from {_and([p['name'] for p in self.people])}." if self.people else \
                    "Nobody yet. Say, watch for an email from, and a name."
            if kind == "off":
                gone = [p for p in self.people if not who or _ANYONE.fullmatch(who) or any(self._fits(p["name"], w) for w in _each(who))]
                if not gone:
                    return f"I wasn't watching for email from {who}." if who else "I wasn't watching for any email."
                self.people = [p for p in self.people if p not in gone]
                self._waiting = [m for m in self._waiting if self._wants(m)]
                self._save()
                return f"I've stopped watching for email from {_and([p['name'] for p in gone])}."
            if not who:
                raise ActionError("Whose email should I watch for?")
            if _ANYONE.fullmatch(who):
                raise ActionError("I can only watch for email from people you name, or I'd be reading out every newsletter. Who is it?")
            names = _each(who)
            for name in names:
                if not any(p["name"].lower() == name.lower() for p in self.people):
                    # Outlook's times are read to the minute, so an email in this very one counts.
                    self.people.append({"name": name, "since": self.now().replace(second=0, microsecond=0)})
            self._save()
        self._wake.set()
        return f"I'll tell you when {_and(names)} {'emails' if len(names) == 1 else 'email'} you. Say stop watching when you've got what you need."

    @property
    def told_at(self) -> float:
        """When he last spoke up about an email."""
        return self._last[1]

    def just_told(self) -> str:
        """Whose email he spoke up about in the last few minutes, or ""."""
        name, at = self._last
        return name if self.clock() - at < JUST_TOLD else ""

    # ---------- noticing ----------
    @staticmethod
    def _fits(shown: str, name: str) -> bool:
        return named(shown, name)

    def is_from(self, m: dict, name: str) -> bool:
        """Whether an email is from them: by the name it shows, or by its address."""
        address = m["address"] if "@" in m["address"] else ""  # inside a school or company it isn't one
        written = re.sub(r"[^\w]+", " ", address.split("@")[0])
        return bool(self._fits(m["sender"], name) or name.lower() == address.lower() or (written and self._fits(written, name)))

    def _wants(self, m: dict) -> bool:
        """Whether an email is from someone picked."""
        return any(m["at"] >= p["since"] and self.is_from(m, p["name"]) for p in self.people)

    @property
    def on(self) -> bool:
        return bool(self.people or any(a.mail_since() for a in self.also))

    def check_held(self):
        """Ask the running watcher to check for mail read on the phone during sleep. Never start Outlook for this."""
        with self._lock:
            if self._watching and self._waiting and not self.playing():
                self._verify = self.checking = True
                self._verified = False  # a failed check mustn't empty the owner's queue
                self._wake.set()

    def look(self) -> bool:
        """Read the inbox. What is new, unread and from someone picked waits to be said. False if Outlook wasn't there."""
        with self._lock:
            since = min((s for s in (*(p["since"] for p in self.people), *(a.mail_since() for a in self.also)) if s), default=None)
            verify, self._verify = self._verify, False
        try:
            if since is None:
                return True
            found = self.outlook.unread_since(max(since, self.now() - LOOK_BACK), most=100, launch=not verify and self.may_start())
            if found is None:
                return False
            with self._lock:
                # Even a look that started before the return belongs to the ordinary watcher.
                self._waiting = [m for m in reversed(found) if m["id"] not in self.told and self._wants(m)]
                self._verified = not self._verify
            for a in self.also:
                # Gmail is for heads-ups only. Never pass its subjects to a reaction's model.
                a.mailed([m for m in found if not m.get("gmail")])
            return True
        finally:
            if verify:
                with self._lock:
                    self.checking = self._verify

    def pending_names(self, since: float) -> list[tuple[str, str, bool]]:
        """Read the watcher's current list without a trip to Outlook or quoting a subject."""
        with self._lock:
            if not self._verified:
                return []
            start = datetime.fromtimestamp(since).replace(second=0, microsecond=0)
            return [(m["id"], unkept(m["sender"]) if m.get("gmail") else m["sender"], bool(m.get("important"))) for m in self._waiting if m["at"] >= start and m["id"] not in self.told]

    def welcomed(self, keys):
        with self._lock:
            self._waiting = [m for m in self._waiting if m["id"] not in keys]
            self.told = [*self.told, *(k for k in keys if k not in self.told)][-KEEP_TOLD:]
            self._save()

    def due(self) -> list[dict]:
        """The emails to speak up about now, all from one person. Each is returned once."""
        with self._lock:
            if not self._waiting or self.quiet() or self.playing():
                return []
            ready = [m for m in self._waiting if m["id"] not in self._reporting]
            if not ready:
                return []
            sender = ready[0]["sender"]
            account = ready[0].get("gmail")
            self.gmail = (account, ready[0]["address"]) if account else None
            mails = [m for m in ready if m["sender"] == sender and m.get("gmail") == account
                     and (not account or m["address"] == ready[0]["address"])]
            self._waiting = [m for m in self._waiting if m not in mails]
            self.told = [*self.told, *(m["id"] for m in mails)][-KEEP_TOLD:]
            mail = getattr(self.outlook, "apple_mail", None)
            self._last = (mail.announced(mails[-1]) if mail and mails[-1].get("source") == "Mail" else sender, self.clock())
            self._save()
        return mails

    def words(self, mails: list[dict]) -> str:
        about = [" ".join(m["subject"].replace("[[", "[").split())[:120] for m in mails]
        text = f"{mails[0]['sender']} has " + ("emailed you" if len(mails) == 1 else f"sent you {len(mails)} emails")
        if about[-1]:
            text += f"{', about' if len(mails) == 1 else ', the last about'} {unkept(about[-1])}"
        if mails[0].get("source") == "Mail":
            text = "In Mail, " + unkept(text)
        if self.taught < TEACH:
            self.taught += 1
            text += ". To hear it, say read it"
        if account := mails[0].get("gmail"):
            return unkept(f"Gmail, {account}. {text}.")
        return text + "."

    # ---------- running ----------
    def run(self):
        for target in (self._watch, self._speak):
            threading.Thread(target=target, name="mail-alerts", daemon=True).start()

    def close(self):
        self._stop.set()
        self._wake.set()

    def _watch(self):
        self._watching = True
        wait = LOOK_EVERY
        while not self._stop.is_set():
            self._wake.clear()
            if self.on and not self.playing():
                try:
                    self.look()
                    wait = LOOK_EVERY
                except Exception as e:  # Outlook is closing, or busy
                    print(f"[email heads-ups] {e.__class__.__name__}: {e}")
                    wait = min(wait * 2, LONGEST_WAIT)
            self._wake.wait(wait)
        self._watching = False

    def _speak(self):
        while not self._stop.wait(1):
            try:
                mails = self.due() if self.say else []
                if mails:
                    why = "New email in Mail" if mails[0].get("source") == "Mail" else "new Gmail" if mails[0].get("gmail") else f"{mails[0]['sender']} emailed the user"
                    self.say(self.words(mails), why)
            except Exception as e:
                print(f"[email heads-ups] {e.__class__.__name__}")


def make_mail_alerts(cfg, outlook) -> MailAlerts | None:
    """From `mail_alerts:` in config.yaml. On when it's missing, though nobody is watched until someone is picked."""
    if outlook is None or not hasattr(outlook, "unread_since") or not (cfg.raw.get("mail_alerts") or {}).get("enabled", True):
        return None
    return MailAlerts(outlook, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_mail_watch.json")
