""" "I'm sharing my screen", and until "I'm done sharing" he keeps what is private off it, and out of what he says aloud.

- Notifications: Windows' Do Not Disturb goes on (quiet_hours.py), and back to how it was. On a Mac this takes the user's Set Focus shortcuts.
- Windows: chats, mail, calendars, sticky notes, password managers, private browser windows and pages such as webmail or a bank are minimised,
  those that open later as well. One the user brings back is left alone. Those still minimised come back at the end.
- His own page: a curtain, the one a visitor's show has (Stage.sharing). None of it leaves the server, so nothing is only painted over.
- His voice: people on a call hear it. News of his own waits, and an answer that may be private is only said after "tell me anyway".

What he can't tell is private counts as private. What he can't hide he says, in the first line and on the page (`still`): nobody may think
they are covered when they aren't. He never ends it by himself, and it lasts over a restart of his.
"""
from __future__ import annotations

import json
import re
import threading
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

from . import in_public
from .actions.pc import ActionError
from .actions.windows import BROWSERS, web_address
from .actions.yes_no import confirm_reply
from .conversation import hidden, shown, unkept
from .mac import IS_MAC
from .personality import normalize
from .quiet_hours import ALARMS, OFF, PRIORITY
from .rewind_eyes import VAULTS
from .shown_watch import Front

EVERY = 2.0 if IS_MAC else 1.0  # seconds between looks at the windows
AGAIN = 5.0             # seconds before a page that was read, or couldn't be, is read once more
STILL_ON = 2 * 3600     # seconds before he says that he is still keeping things back
LONGEST_AWAY = 12 * 3600  # started again later than this after he last was up, it is over
KEY = "screen_share"

# ---------- what is said to him ----------
_LEAD = re.compile(r"^(?:(?:hey|so|and|ok|okay|oh|um|well|right|alright|now|please|heads up|just so you know|by the way|jarvis) )+|(?: (?:please|now|jarvis|sir|by the way))+$")
_SCREEN = r"(?:my|the|this) (?:pc |computer |laptop |whole |entire |main |other |second |browser |chrome )?(?:screen|display|monitor|window|tab)(?: again)?"
_WITH = r"(?: (?:with|to|on|in|over|for) .+)?"
_IS_ON = r"screen ?shar(?:e|ing)(?: mode)?"
_START = re.compile(
    rf"(?:i'm|i am|im|we're|we are)(?: (?:just|currently|now|about to|going to|gonna|starting to))* (?:sharing|share|screen ?sharing|screen ?share|presenting)(?: {_SCREEN}){_WITH}|"
    rf"(?:i'm|i am|im)(?: (?:just|currently|now|about to|going to|gonna|starting to))* screen ?shar(?:ing|e){_WITH}|"
    rf"(?:i'll|i will|let me|i need to|i have to|i want to)(?: just)? (?:be )?(?:sharing|share) {_SCREEN}{_WITH}|"
    r"(?:i'm|i am|im)(?: (?:just|currently|now))* sharing(?: now| again)?|"
    rf"(?:they|everyone|everybody|people|my (?:class|friends|teacher|team)) can see {_SCREEN}|"
    rf"(?:(?:turn|switch) on |start |go into |enter )?{_IS_ON}(?: on)?|(?:turn|switch) {_IS_ON} on|"
    rf"(?:hide|cover|put away) (?:my|the|all my|everything) ?(?:private|personal)?(?: (?:stuff|things|windows|messages))?,? (?:i'm|i am|while i'm|because i'm|as i'm) (?:about to share|going to share|sharing) {_SCREEN}{_WITH}")
_STOP = re.compile(
    rf"(?:i'm|i am|im|we're|we are) (?:done|finished|through)(?: with)? (?:sharing|presenting|screen ?sharing|the screen ?share)(?: {_SCREEN})?{_WITH}|"
    rf"(?:i've|i have|i|we've|we) (?:just )?(?:stopped|finished|ended|done) (?:sharing|presenting|screen ?sharing|the screen ?share)(?: {_SCREEN})?{_WITH}|"
    rf"(?:i'm|i am|im|we're|we are) (?:not|no longer) (?:sharing|presenting|screen ?sharing)(?: {_SCREEN})?(?: any ?more)?|"
    rf"(?:they|nobody|no one|people) (?:can't|can not|cannot|can no longer|can) see {_SCREEN}(?: any ?more)?|"
    rf"(?:turn|switch) off {_IS_ON}|(?:turn|switch) {_IS_ON} off|(?:stop|end|exit|leave) {_IS_ON}|{_IS_ON} (?:off|over|is over)")
_OVER = re.compile(rf"(?:stop|quit|done|finished|stopped) (?:sharing|presenting|screen ?sharing)(?: {_SCREEN})?{_WITH}|" r"(?:stop|quit) (?:hiding(?: (?:things|everything|my (?:stuff|things|windows)))?)|(?:the )?(?:sharing|call|meeting|presentation)(?:'s| is) over|(?:put|bring) (?:everything|my windows|it all) back")  # only while it is on
_STATUS = re.compile(rf"(?:am i|are we)(?: still)? (?:sharing|screen ?sharing)(?: {_SCREEN})?|is {_IS_ON}(?: still)? on|are you (?:still )?(?:hiding|covering|keeping) (?:things|my (?:stuff|things|windows))(?: hidden| back)?")
_SEE = re.compile(rf"what (?:can|could|will|would) (?:they|people|everyone|everybody|others)(?: still)? see(?: on {_SCREEN})?|what are you(?: still)? (?:hiding|keeping back)|"
                  r"what (?:can't you|can you not|aren't you|didn't you|couldn't you) (?:hide|hiding)|what's still showing|am i covered")
_TELL = re.compile(r"(?:(?:yes|yeah|ok|okay|no|go on|it's fine|it's ok|sure) )*(?:(?:just )?(?:tell me|say it|say it out loud|read it|read it out|go ahead)(?: (?:anyway|anyways|out loud|aloud|then))+|tell me)")
_EARS = re.compile(r"(?:(?:they|nobody|no one|people|everyone) )(?:can't|cannot|can not|can) hear you|only i can hear you|(?:i'm|i am|i've got|i have)(?: on| wearing)?(?: my)? (?:headphones|a headset|earphones|earbuds|airpods|headset)(?: on)?")
_NO_EARS = re.compile(r"(?:they|people|everyone|everybody) can hear you")
_MISSED = re.compile(r"what (?:did i miss|have i missed|came up)(?: (?:while|when) i was (?:sharing|presenting)(?: .*)?| during the .+)?|(?:tell|read) me what (?:i missed|came up)")

# ---------- what is private ----------
# Names a chat, a mailbox, a calendar, or notes to oneself. Meetings (Teams, Zoom, Meet) are not here: they may be what is being shared.
_APPS = {
    "whatsapp", "whatsapp.root", "whatsappdesktop", "discord", "discordptb", "discordcanary", "telegram", "signal", "messenger", "slack", "viber", "skype", "line", "wechat", "weixin", "kakaotalk", "instagram", "beeper", "element",
    "phoneexperiencehost", "phonelink", "messages", "facetime", "imessage", "snapchat",
    "outlook", "olk", "hxoutlook", "hxcalendarappimm", "hxmail", "thunderbird", "mailspring", "em client", "mailclient", "mail", "microsoftoutlook", "spark", "superhuman", "airmail", "protonmail", "protonmailbridge",
    "calendar", "fantastical", "notioncalendar", "microsoft.notes", "stickynotes", "stikynot", "stickies", "notes", "contacts", "reminders", "journal", "passwords", "keychainaccess",
    "1password", "bitwarden", "keepass", "keepassxc", "lastpass", "dashlane", "credentialuibroker"} | VAULTS
# Apps from the Store all belong to one program of Windows', so their title is all there is to go by.
_FRAMES = {"applicationframehost"}
_STORE = re.compile(r"(?:.* [-–] )?(?:whatsapp(?: beta)?|messenger|instagram|telegram desktop|mail|calendar|people|phone link|sticky notes|outlook(?: \(new\))?|skype|viber|line|messaging)(?: [-–] .*)?", re.I)
_PRIVATE_WINDOW = re.compile(r"InPrivate|\bIncognito\b|Private Browsing|\(Private\)|تصفح خاص", re.I)
_SITES = re.compile(
    r"^(?:mail|calendar|messages|contacts|keep|photos|voice)\.google\.com$|^(?:outlook|mail|calendar)\.(?:live|office|office365|cloud\.microsoft|yahoo|aol|zoho|proton)\b|^mail\.|^webmail\.|(?:^|\.)(?:gmail|hotmail|tutanota|fastmail|superhuman)\.com$|"
    r"(?:^|\.)(?:whatsapp|messenger|discord|slack|signal|snapchat|wechat|textnow)\.(?:com|org)$|^web\.(?:whatsapp|telegram)\.|(?:^|\.)telegram\.org$|"
    r"(?:^|\.)(?:1password|bitwarden|lastpass|dashlane|nordpass|keepersecurity|proton)\.(?:com|eu|me)$|bank|paypal|(?:^|\.)(?:wise|revolut|venmo|coinbase|binance)\.com$")
_PATHS = re.compile(r"^https?://(?:www\.)?(?:icloud\.com/(?:mail|calendar|contacts|notes|photos|reminders)|instagram\.com/direct|facebook\.com/messages|(?:x|twitter)\.com/messages|linkedin\.com/messaging|reddit\.com/(?:chat|message))", re.I)
_HERE = re.compile(r"^(?:localhost|127\.|\[?::1)")  # what they are building, and perhaps showing
_UNREAD = {"firefox.exe", "safari.exe", "zen.exe", "librewolf.exe", "waterfox.exe", "arc.exe", "opera_gx.exe", "tor.exe"}
_MEETINGS = {"ms-teams", "teams", "msteams", "zoom", "zoom.us", "webex", "ciscocollabhost", "webexmta"}

# ---------- what he says of his own that is his alone ----------
KEPT_BACK = "That may have something private in it, and you're sharing your screen. Say tell me anyway, and I will."
CURTAIN = "You're sharing your screen, so I've put names, messages and answers away."
LEAVING = "That's about to go. Say undo to stop it."
_OPEN = in_public._OPEN_LOCAL - {None, "", "cache", "clip", "gaming"} | {KEY, "show"}
_CAPITAL = re.compile(r"\b[A-Z][^\W\d_]*(?:'[a-z]+)?")
_BEGINS = re.compile(r"(?:^|[.!?:\n])[\s\"“(*#>\d.-]*$")
_ORDERS = re.compile(r"(?:(?:please|jarvis|can you|could you|will you) )*(?:open|close|play|pause|resume|stop|start|skip|turn|set|switch|change|make|move|mute|unmute|minimi[sz]e|maximi[sz]e|cancel|clear|remind|wake|add|put|go)\b")
_SECRETS = re.compile(r"[\w.+-]+\s?@\s?[\w-]+\.\w+|\+?\d(?:[\s().-]?\d){6,}|\b(?:e ?-?mails?|whats ?app|inbox|unread|grades?|passwords?|passcodes?|calendar|appointments?|remind\w*)\b", re.I)


def understand(text: str, on: bool = False) -> str:
    """ "start", "stop", "status", "see", "ears", "no ears" or "missed", else ""."""
    t = _LEAD.sub("", normalize(text.replace("’", "'")))
    for what, words in (("stop", _STOP), ("start", _START), ("status", _STATUS), ("see", _SEE)):
        if words.fullmatch(t) and not (what == "stop" and re.search(r" can see ", t) and not re.match(r"(?:nobody|no one) ", t)):
            return what
    if on:
        for what, words in (("stop", _OVER), ("no ears", _NO_EARS), ("ears", _EARS)):
            if words.fullmatch(t) and not (what == "ears" and re.search(r" can hear ", t) and not re.match(r"(?:nobody|no one|only i) ", t)):
                return what
    return ""


def program(w) -> str:
    return re.sub(r"\.exe$", "", w.exe.lower()).strip()


def private_app(w) -> bool:
    name = program(w)
    return name in _APPS or name.replace(" ", "") in _APPS or name in _FRAMES and bool(_STORE.fullmatch(w.title.strip()))


def private_page(address: str) -> bool:
    """Whether a page is somebody's mail, chats, money or a sign-in. What they run on this computer themselves is not."""
    url = web_address(address)
    host = (urlsplit(url).hostname or "").lower() if url else ""
    if not host or _HERE.match(host):
        return False
    return bool(_SITES.search(host) or _PATHS.match(url) or Front(address=url).hidden)


def _many(n: int, what: str) -> str:
    return f"{'one' if n == 1 else n} {what}{'' if n == 1 else 's'}"


def _tuples(x):
    return tuple(_tuples(y) for y in x) if isinstance(x, (list, tuple)) else x


class ScreenShare:
    def __init__(self, brain, desktop=None, quiet=None, *, file=None, mac: bool = IS_MAC, hide=(), leave=(), clock=time.time, boot=None):
        """desktop: windows.Desktop, or None where he can't see the windows. quiet: a QuietHours, or None where notifications aren't his to switch.
        hide, leave: words in a title, a program or an address, from config.yaml."""
        self.brain, self.desktop, self.quiet, self.file, self.mac, self.clock = brain, desktop, quiet, file, mac, clock
        self.hide, self.leave = ([str(w).lower() for w in words if str(w).strip()] for words in (hide, leave))
        self.news_file = file.with_name(".jarvis_kept_back.json") if file else None
        self.boot = boot or _booted
        self.user = str(brain.cfg.raw.get("user_name", "sir"))
        self.say = lambda text: None   # says a line of his own by himself, set by main
        self.busy = lambda: True       # whether he is answering something just now, set by main
        self.names = lambda: getattr(brain, "people", lambda: ())()
        self.on, self.ears, self.since = False, False, 0.0
        self.projecting = False  # a live PowerPoint show holds even bells and public announcements
        self.silenced = ""             # "all", "priority", or "" when notifications still come up
        self._was = ""                 # the profile to go back to, "" if nothing of theirs was changed
        self._away: dict[int, tuple] = {}   # windows he minimised: how each was, for put_back
        self._theirs: set[int] = set()      # ones they brought back: left alone from then on
        self._pages: dict[tuple, tuple] = {}  # (window, title): (when it was read, private or not, or None if that can't be told)
        self._unread, self._meeting = False, False
        self.withheld = ""             # the answer that waits for "tell me anyway"
        self._news: list[str] = [str(n) for n in self._read(self.news_file, [])]
        self._told: set[str] = set()
        self._known, self._known_at = (), -1e9
        self._look = threading.Lock()  # one look at the windows at a time
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hushing: threading.Thread | None = None
        self._blind = False             # the watching has failed: what opens now stays up
        self._lost = 0                  # windows that couldn't be brought back
        self._dropped: list[str] = []   # what wasn't said on the way to an answer
        self._mine = threading.local()  # .open: what is said now, on this thread, may be heard

    # ---------- what is asked ----------
    def handle(self, text: str, sure: bool = True, far: bool = False) -> tuple[str, bool] | None:
        """(what to say, whether it is the answer that was kept back), or None if it is about something else. sure: these are the user's own
        words. far: asked from their phone or their other computer."""
        self._dropped = []
        if self.on and self.withheld and not far:
            t = normalize(text.replace("’", "'"))
            if _TELL.fullmatch(t) or confirm_reply(text) == "yes":  # a yes would else be to a question they haven't heard
                if not sure:  # whoever is on the call has heard which words to say
                    return f"Say “Jarvis, tell me anyway”, {self.user}, and I will.", False
                return self._tell()
        what = understand(text, self.on)
        if not what:
            if not self.on and self._news and _MISSED.fullmatch(_LEAD.sub("", normalize(text))):
                news, self._news = self._news, []
                self._note_news()
                return " ".join(news), False
            self._let_go()
            return None
        if what == "start":
            return self.start(), False
        if not self.on:
            said = {"stop": "I wasn't hiding anything.", "see": "Whatever is on your screen, as I'm hiding nothing just now. Say I'm sharing my screen, and I'll put private things away."}
            return said.get(what, f"Not as far as I know, {self.user}. Say I'm sharing my screen, and I'll put private things away."), False
        if what == "stop":
            return (self.stop() if sure else f"Say “Jarvis, I'm done sharing”, {self.user}, and I'll put everything back."), False
        if what == "ears":
            if not sure:
                return "Tell me that by name, and I'll speak freely.", False
            self.ears = True
            return "Then I'll answer aloud as usual. The screen stays covered.", False
        if what == "no ears":
            self.ears = False
            return "Then I'll be careful what I say.", False
        if what == "status":
            return f"You are, as far as I know, {self.user}. {self._doing()} Say I'm done sharing when you've stopped.", False
        return f"{self._doing()} {self._aloud()}", False

    def _let_go(self):
        """They have gone on to something else: the answer is told afterwards. A question of his stays as long as a yes would be to it."""
        a = self.brain.actions
        if self.withheld and not (a and getattr(a, "awaiting", bool)()):
            self._later(self.withheld)
            self.withheld = ""

    def _later(self, text: str):
        """Something to tell them once they have stopped sharing."""
        if text and text not in self._news:
            self._news.append(unkept(text))
            self._note_news()

    def _tell(self) -> tuple[str, bool]:
        if getattr(self._bus(), "muted", {}).get("voice") and not self.ears:
            return "My voice is off, so I could only put it on the screen. Ask me again once you've stopped sharing.", False
        said, self.withheld = self.withheld, ""
        return said, True

    # ---------- on and off ----------
    def _stage(self):
        """His display, or None while it is off."""
        stage = self.brain.stage
        return stage if hasattr(getattr(stage, "bus", None), "project") else None

    def _bus(self):
        return getattr(self._stage(), "bus", None)

    def start(self) -> str:
        if self.on:
            return f"I'm keeping things private already, {self.user}. Say I'm done sharing when you've stopped."
        stage, guard = self._stage(), getattr(self.brain, "guard", None)
        if stage is None:
            return "I can only do that with my display open, and it isn't. Nothing is hidden."
        if guard and guard.on:
            return "I'm guarding your computer just now, and can't do both. Nothing is hidden."
        with self._lock:
            self.on, self.ears, self.since, self.silenced, self._was = True, False, self.clock(), "", ""
            self.withheld, self._blind = "", False  # what they missed last time and haven't asked about is kept
            self._away, self._theirs, self._pages, self._told, self._stuck = {}, set(), {}, set(), False
        self._raise_curtain()  # first, as it is the quickest and has the most on it
        aloud = getattr(self.brain, "aloud", None)
        if aloud and aloud.on and not aloud.on_phone:
            aloud.pause()
        hush = self._hushing = threading.Thread(target=self._hush, daemon=True)
        hush.start()
        put = self._sweep()
        hush.join(30)  # three tries of eight seconds, at the very worst
        self._save()
        self._raise_curtain()  # with what is still showing, now that it is known
        self._watch()
        done = [{"all": "notifications are off", "priority": "Do Not Disturb is on"}.get(self.silenced, ""), f"I've put {_many(put, 'window')} away" if put else "" if self.desktop else ""]
        done = [d for d in done if d]
        first = f"{' and '.join(done)[:1].upper()}{' and '.join(done)[1:]}. " if done else ""
        return f"{first}I'll keep names and messages to myself until you say you're done sharing. {self._aloud()}"

    def _raise_curtain(self, line: str = ""):
        stage = self._stage()
        if stage and self.on:
            if getattr(getattr(self.brain, "guest", None), "on", False):
                return self.brain.guest.curtain()
            stage.bus.share = self
            stage.sharing(line or CURTAIN, self.still())

    def stop(self) -> str:
        if getattr(getattr(self.brain, "guest", None), "on", False):
            return "I can't take down the curtain in guest mode."
        with self._lock:
            if not self.on:
                return "I wasn't hiding anything."
            self.on = False
            self._later(self.withheld)
            self.withheld = ""
        self._stop.set()
        with self._look:  # not while one is being put away
            back = self._put_back()
        if self._hushing:
            self._hushing.join(30)  # or Do Not Disturb would come on after this
        ok = self._unhush()
        self._save()
        stage = self._stage()
        if stage:
            stage.bus.share = None
            stage.sharing(None)
        news = len(self._news)
        said = ["You're no longer covered." if not back else f"Your {'window is' if back == 1 else f'{back} windows are'} back, and nothing is hidden any more."]
        if self._lost:
            said.append(f"{_many(self._lost, 'window')[:1].upper()}{_many(self._lost, 'window')[1:]} I put away {'is' if self._lost == 1 else 'are'} still on your {'Dock' if self.mac else 'taskbar'}.")
        if not ok:
            said.append("Check Focus in Control Centre. I couldn't switch it back." if self.mac else
                        "I couldn't turn Do Not Disturb off again, so look at that in Windows' settings.")
        if news:
            said.append(f"{'One thing' if news == 1 else f'{news} things'} came up meanwhile. Ask me what you missed.")
        return " ".join(said)

    def begin(self):
        """He has just been started. Whoever was sharing when he closed may still be."""
        if self.on:
            return
        kept = self._read(self.file, {})
        if not kept:
            return
        self._was = kept.get("was", "")
        if not kept.get("on") or abs(kept.get("boot", 0) - self.boot()) > 60 or self.clock() - kept.get("seen", 0) > LONGEST_AWAY or self._stage() is None:
            self._unhush()
            self._save()
            return
        self.on, self.since, self.silenced = True, kept.get("since", self.clock()), kept.get("silenced", "")
        self._away = {int(w): _tuples(how) for w, how in kept.get("away", [])}
        self._theirs, self._stuck = set(kept.get("theirs", [])), bool(kept.get("stuck"))
        self._raise_curtain()
        self._watch()

    def close(self):
        """He is closing. What is hidden stays so: they may still be sharing, and nothing may come up because he left."""
        self._stop.set()
        if self.on:
            self._later(self.withheld)
            self._save()

    # ---------- the file ----------
    def _save(self):
        if not self.file:
            return
        try:
            if not self.on and not self._was:
                self.file.unlink(missing_ok=True)
                return
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps({"on": self.on, "since": self.since, "seen": self.clock(), "boot": self.boot(), "was": self._was, "silenced": self.silenced,
                                             "away": list(self._away.items()), "theirs": sorted(self._theirs), "stuck": self._stuck}), encoding="utf-8")
        except (OSError, TypeError) as e:
            print(f"[screen share] couldn't note that it is on: {e.__class__.__name__}")

    def _note_news(self):
        """What waits to be told, so that a restart doesn't lose it. The file is there only as long as something waits."""
        if not self.news_file:
            return
        try:
            if self._news:
                self.news_file.parent.mkdir(parents=True, exist_ok=True)
                self.news_file.write_text(json.dumps(self._news, ensure_ascii=False), encoding="utf-8")
            else:
                self.news_file.unlink(missing_ok=True)
        except OSError as e:
            print(f"[screen share] couldn't keep what waits to be told: {e.__class__.__name__}")

    @property
    def news(self) -> list[str]:
        return list(self._news)

    def drop_news(self, lines=None):
        """Forget what waits to be told, all of it or these lines (known.py)."""
        self._news = [n for n in self._news if lines is not None and n not in lines]
        self._note_news()

    @staticmethod
    def _read(file, nothing):
        try:
            kept = json.loads(file.read_text(encoding="utf-8")) if file else nothing
            return kept if isinstance(kept, type(nothing)) else nothing
        except (OSError, ValueError):
            return nothing

    # ---------- notifications ----------
    def _hush(self):
        if not self.quiet:
            return
        if self.mac:
            if self.quiet.start("sharing"):
                self.silenced, self._was = "priority", "sharing"
            return
        was = self.quiet.now()
        if not was:
            return
        now = was if was == ALARMS else self.quiet.set(ALARMS)
        if now != ALARMS and now != PRIORITY:
            now = self.quiet.set(PRIORITY)
        self.silenced = {ALARMS: "all", PRIORITY: "priority"}.get(now, "")
        self._was = was if now != was else ""

    def _unhush(self) -> bool:
        if not self._was or not self.quiet:
            return True
        ok = self.quiet.stop("sharing") if self.mac else self.quiet.set(self._was) == self._was
        if ok:
            self._was = ""
        return ok

    # ---------- windows ----------
    def _private(self, w) -> bool | None:
        """Whether a window is to be put away. None: a browser he can't see into."""
        told = f"{w.title} {program(w)}".lower()
        if any(word in told for word in self.leave):
            return False
        if any(word in told for word in self.hide) or private_app(w) or _PRIVATE_WINDOW.search(w.title) and w.exe in BROWSERS | _UNREAD:
            return True
        if w.exe in _UNREAD and w.exe not in BROWSERS:
            return None
        if w.exe not in BROWSERS:
            return False
        key, now = (w.id, w.title), self.clock()
        at, was = self._pages.get(key, (-1e9, None))
        if now - at < AGAIN:
            return was
        if self.desktop.is_private(w):
            is_private = True
        else:
            page = self.desktop.page(w)
            address = page.address if page else ""
            is_private = None if not page else private_page(address) or any(word in address.lower() for word in self.hide)
            if is_private and any(word in address.lower() for word in self.leave):
                is_private = False
        self._pages[key] = (now, is_private)
        return is_private

    def _sweep(self) -> int:
        """Puts away what is private and showing. How many windows that was."""
        if not self.desktop:
            return 0
        with self._look:
            try:
                windows = self.desktop.windows()
            except Exception as e:
                print(f"[screen share] couldn't look at the windows: {e.__class__.__name__}")
                self._unread = True
                return 0
            unread, private, came_back = False, [], False
            met, self._meeting = self._meeting, any(program(w) in _MEETINGS for w in windows)
            there = {w.id for w in windows}
            self._pages = {k: v for k, v in self._pages.items() if k[0] in there}
            for w in windows:
                if w.minimised:
                    continue
                if w.id in self._away:  # they have brought it back, so they want it there
                    self._away.pop(w.id)
                    self._theirs.add(w.id)
                    came_back = True
                if w.id in self._theirs:
                    continue
                is_private = self._private(w)
                if is_private:
                    private.append(w)
                unread = unread or is_private is None
            changed, self._unread = unread != self._unread or bool(came_back) or met != self._meeting, unread
            put = 0
            if private and self.on:
                try:
                    how = {entry[0]: entry for entry in self.desktop.snapshot()}
                except Exception:
                    how = {}
                for w in private:
                    try:
                        self.desktop.minimise(w.id)
                        self._away[w.id] = how.get(w.id, ())
                        put += 1
                    except Exception as e:  # one that runs as administrator, or has just gone
                        print(f"[screen share] couldn't put a window away: {e.__class__.__name__}")
                        self._theirs.add(w.id)
                        self._stuck = True
                        changed = True
        self._news_of_windows = (put, came_back, changed)
        return put

    _news_of_windows, _stuck = (0, False, False), False

    def _put_back(self) -> int:
        """Those he put away that still are, the one that was in front last. How many."""
        self._lost = 0
        if not self.desktop or not self._away:
            self._away = {}
            return 0
        away, self._away = self._away, {}
        small, back = set(away), 0
        try:
            small = {w.id for w in self.desktop.windows() if w.minimised} & set(away)
            back = self.desktop.put_back([how for w, how in reversed(list(away.items())) if how and w in small])
        except Exception as e:
            print(f"[screen share] couldn't put the windows back: {e.__class__.__name__}")
        self._lost = max(0, len(small) - back)
        return back

    def _watch(self):
        self._stop = stop = threading.Event()

        def run():
            saved, failed = self.clock(), 0
            while not stop.wait(EVERY):
                try:
                    self.look()
                    failed = 0
                except Exception as e:  # he goes on watching, whatever it was
                    failed += 1
                    print(f"[screen share] a look failed: {e.__class__.__name__}: {e}")
                if (failed >= 3) != self._blind:
                    self._blind = failed >= 3
                    if self.on:
                        self._raise_curtain()
                if self.clock() - saved > 60:
                    saved = self.clock()
                    self._save()
        self._thread = threading.Thread(target=run, name="screen share", daemon=True)
        self._thread.start()

    def look(self):
        """One round, while it is on: what has opened, what they brought back, and whether it has been very long."""
        if not self.on:
            return
        self._sweep()
        put, came_back, changed = self._news_of_windows
        if not self.on:
            return
        if put or changed:
            self._save()
            self._raise_curtain()
        if came_back:
            self._once("back", "A window I'd put away is showing again. I'll leave it, as you brought it back.")
        elif put:
            self._once("put", "I've put a window away. Open it again if you want it up, and I'll leave it.")
        if self.clock() - self.since > STILL_ON:
            self._once("long", "I'm still keeping things private. Say I'm done sharing when you've stopped.")

    def _once(self, what: str, line: str):
        if what not in self._told:
            self._told.add(what)
            threading.Thread(target=self._say, args=(line,), name="screen share says", daemon=True).start()  # he may be in the middle of something, and the windows can't wait

    def _say(self, line: str):
        with self.free_to_say():
            if self.on:
                self.say(line)

    # ---------- what is still to be seen ----------
    def still(self) -> list[str]:
        """What he can't hide, in words that anyone may read, as they are on the screen too."""
        out = []
        if not self.silenced:
            out.append("Notifications: turn them off yourself, in Control Centre, under Focus" if self.mac else "Notifications: turn on Do Not Disturb yourself, in Windows' settings under Notifications")
        elif self.silenced == "priority":
            out.append("Notifications from the apps and people you've given priority")
        out.append("The names on your browser's tabs and bookmarks" + ("" if self.mac else ", and on your taskbar"))
        out.append("A name I don't know, if an answer begins with it")
        out.append("Files on your desktop, and anything inside a window that is open")
        if not self.desktop:
            out.append("Your windows: I can't see which are private here")
        if self._unread:
            out.append("A browser window I can't see into")
        if self._blind:
            out.append("Windows that open from now on: I can't watch for them just now")
        if self._stuck:
            out.append("A window I wasn't allowed to put away")
        if self._theirs and not self._stuck:
            out.append("The window you brought back")
        if self._meeting:
            out.append("Chats inside your meeting app")
        out.append("Pop-ups that apps such as Steam or Discord draw themselves, and a new private window for about a second")
        return out

    def _doing(self) -> str:
        away = len(self._away)
        hush = {"all": "Notifications are off", "priority": "Do Not Disturb is on, though the apps you gave priority still get through"}.get(self.silenced, "Notifications are still on")
        return f"{hush}, {_many(away, 'window')} {'is' if away == 1 else 'are'} put away, and my own screen is covered." if away else f"{hush}, and my own screen is covered."

    def _aloud(self) -> str:
        """The part of `still` that is worth hearing at once."""
        parts = []
        if not self.silenced:
            parts.append("Turn notifications off yourself, in Control Centre under Focus, as macOS won't let me without your two working Focus shortcuts." if self.mac else
                         "I couldn't turn notifications off, so turn on Do Not Disturb yourself.")
        elif self.silenced == "priority":
            parts.append("Apps you gave priority can still notify you.")
        if not self.desktop:
            parts.append("I can't see your windows here, so put the private ones away yourself.")
        elif self._blind:
            parts.append("I can't watch for new windows just now, so be careful what you open.")
        elif self._unread:
            parts.append("There's a browser window I can't see into, so check that one.")
        parts.append(f"I can't hide the names on your tabs{'' if self.mac else ' and taskbar'}, your desktop files, or what's inside a window you leave open.")
        return " ".join(parts)

    # ---------- what may be heard ----------
    @contextmanager
    def free_to_say(self):
        """What is said on this thread meanwhile has been looked at, or is his own."""
        was = getattr(self._mine, "open", False)
        self._mine.open = True
        try:
            yield
        finally:
            self._mine.open = was

    def _people(self):
        if self.clock() - self._known_at > 60:
            try:
                self._known = tuple(str(n) for n in self.names() if n and str(n).lower() != self.user.lower())
            except Exception:  # a file of theirs that can't be read: the last ones do
                pass
            self._known_at = self.clock()
        return self._known

    def names_someone(self, text: str) -> bool:
        return in_public.without_names(text, self._people()) != text

    def tame(self, text: str) -> bool:
        """Whether a line of his that nothing is known about is one anybody may hear: "One moment, sir.", but no name, number or matter of theirs."""
        return in_public.tame(text.replace(self.user, "sir") if self.user else text, self._people())

    def aloud(self, text):
        """What of something about to be said in the room may be heard there, or None. Everything he says while this is on comes by here."""
        if self.projecting:
            return None
        if self.ears or getattr(self._mine, "open", False):
            return text
        if isinstance(text, (list, tuple)):
            return [t for t in text if isinstance(self.aloud(t), str)] or None
        if not isinstance(text, str):
            return None  # an answer still being written, or something read out
        if text in _stock(self.user) or self.tame(text):
            return text
        if self.names_someone(text) or _SECRETS.search(text) or in_public.matter(text, self._people()):
            if self.busy():
                self._dropped.append(text)  # part of an answer, not just another way of saying "one moment"
            else:
                self._later(text)  # he spoke up by himself
        return None

    def _is_open(self, text: str, asked: str, details: dict, spoken: bool) -> bool:
        """Whether an answer may be heard and shown. The question, what was used for it, and the answer itself each have a say."""
        local, steps = details.get("local"), [s for s in details.get("steps") or [] if isinstance(s, dict)]
        if local == KEY:
            return True
        if asked and spoken and not self.names_someone(asked) and self._only_repeats(text, asked):
            return True
        if not asked or not local and self._unknown_name(text, asked if spoken else "") or self.names_someone(text) or self.names_someone(asked) or _SECRETS.search(text) or hidden(text) != shown(text):
            return False
        topic = in_public.topics([{"text": asked, "steps": steps, "local": None if local in _OPEN or not local else local}], self._people())[0][0]
        if topic:
            return False
        return bool(local in _OPEN or not local and not in_public.of_theirs(text))

    def _unknown_name(self, text: str, asked: str) -> bool:
        """Whether an answer has what looks like a name, his own list knowing it or not. One in a question they asked aloud has been heard."""
        heard = {w.lower() for w in re.findall(r"[^\W\d_]+", asked)}
        for m in _CAPITAL.finditer(text):
            word = m[0].removesuffix("'s")
            if not (word.isupper() or word.lower() in heard or word.startswith("I'") or _BEGINS.search(text[:m.start()])):  # DNA, France in a question about it, I'm, and what begins a sentence
                return True
        return False

    def _only_repeats(self, text: str, asked: str) -> bool:
        """ "Timer set for five minutes": what he says once they have told him to do something, with nothing in it that they didn't say aloud."""
        heard = {w.lower() for w in re.findall(r"\w+", asked)}
        return bool(_ORDERS.match(normalize(asked))) and self.tame(re.sub(r"\w+", lambda w: "it" if w[0].lower() in heard and not re.fullmatch(r"your?", w[0], re.I) else w[0], text))

    def screen(self, reply, entry: dict | None, scheduled: bool = False):
        """(the reply as it may be said and shown, whether it was kept back). None for a reply nobody waits for: it is told afterwards."""
        from dataclasses import replace

        dropped, self._dropped = self._dropped, []
        whole = " ".join(shown(d) for d in dropped if shown(d) not in shown(reply.spoken))
        told = f"{whole} {shown(reply.spoken)}".strip()
        if reply.details.get("kept_back"):  # they have asked for it
            self._raise_curtain("I've said that aloud, and kept it off the screen.")
            return replace(reply, board=None), False
        if self._is_open(shown(reply.text), (entry or {}).get("text", ""), reply.details, (entry or {}).get("source") == "voice") and not whole:
            self._raise_curtain(shown(reply.text) if reply.details.get("local") != KEY else "")
            return replace(reply, board=None), False
        if scheduled:
            self._later(told)
            return None, True
        if self.ears:
            self._raise_curtain("I've said that aloud, and kept it off the screen.")
            return replace(reply, board=None), False
        self.withheld = unkept(told)
        self._raise_curtain(KEPT_BACK)
        return replace(reply, text=KEPT_BACK, spoken=KEPT_BACK, board=None, card=None), True

    def hold(self, text: str, bell: str) -> str | None:
        """What may be said now of something he says by himself, or None: it is told afterwards. bell: the few words that say only that it is time."""
        if self.projecting:
            self._later(text)
            return None
        if getattr(self._mine, "open", False):
            return text
        if bell != "Time's up.":
            self._later(text)
        return bell or None


def _stock(user: str) -> set[str]:
    """Every line of his for "one moment", "yes?" and the like."""
    from . import personality

    return {line.lstrip("~").replace("{user}", user) for lines in vars(personality).values() if isinstance(lines, list) for line in lines if isinstance(line, str)}


def _booted() -> float:
    try:
        import psutil

        return psutil.boot_time()
    except Exception:
        return 0.0


def make_screen_share(cfg, brain, desktop=None) -> ScreenShare | None:
    """From `screen_share:` in config.yaml. None when it is switched off there."""
    import sys

    c = cfg.raw.get("screen_share") or {}
    if not c.get("enabled", True):
        return None
    pc = getattr(getattr(brain, "actions", None), "pc", None)
    quiet = getattr(getattr(brain, "apple_apps", None), "focus", None)
    if pc and sys.platform == "win32":
        from .actions.windows import Desktop
        from .quiet_hours import QuietHours

        desktop, quiet = desktop or Desktop(pc), QuietHours()
    return ScreenShare(brain, desktop if pc else None, quiet, file=cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_screen_share.json",
                       hide=c.get("hide") or (), leave=c.get("leave") or ())
