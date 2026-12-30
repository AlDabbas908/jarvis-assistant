"""“Install OBS”, “update all my apps”, “which apps need updating?”. winget does it on Windows and Homebrew on a Mac (app_installer.py), so there is no web page
to find, no installer to click through and nothing from anywhere but the official lists (app_catalogue.py).

He says which program he found, whose it is and where it comes from, and installs it once the user says yes. An update of everything shows the whole list first and
leaves alone what is open, what sees to itself and what he runs on himself. What takes long is done while he carries on, and he says how it went.
"""
from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from . import failures
from .request_words import after_preface
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from . import app_running
from .app_catalogue import ALIASES, App, Catalogue, norm
from .app_running import OPEN, SHUT, UNKNOWN
from .app_installer import DONE, FAILED, RESTART, STOPPED, THERE, Installer, Result, Update
from .commands import ANOTHER_STEP
from .mac import IS_MAC

QUICK = .18       # how long he waits before he says that he is on it
MOST = 12         # apps in one request
ABOUT = "apps to install or update"

_APPS = r"(?:apps?|applications?|programs?|software|programmes?)"
_LEAD = r"(?:(?:please|jarvis|can you|could you|will you|would you|go ahead and|go and|i want you to|i need you to|hey|just) )*"
# On a PC "my Mac" is another computer (other_computer.py), and on a Mac it has become "my computer" by now.
_TAIL = r"(?: (?:for me|please|now|on (?:my|this|the) (?:pc|computer|laptop|machine)|on here|to the (?:latest|newest) version|if (?:there is|there's) (?:an update|a (?:newer|new) (?:one|version))))*"
_OPEN_AFTER = r"(?P<open>,? (?:and|then|and then) (?:open|launch|start|run) (?:it|them))?"
_INSTALL = re.compile(rf"{_LEAD}(?:(?:download|get|fetch) and )?(?:install|set up and install)(?: me)? (?P<what>.+?){_OPEN_AFTER}{_TAIL}")
# "Download" alone may refer to a file, an attachment or a song. Only take familiar app names.
_DOWNLOAD = re.compile(rf"{_LEAD}download(?: me)? (?P<what>.+?){_OPEN_AFTER}{_TAIL}")
_PROGRAMS = {*ALIASES, *ALIASES.values(), "spotify", "steam", "discord", "firefox", "tailscale", "7-zip", "obsidian"} - {"code"}
_ALL = re.compile(rf"{_LEAD}(?:update|upgrade) (?:(?:all(?: of)? )?(?:(?:my|the) )?(?:apps|applications|programs|software|programmes)|every (?:app|program|application)){_TAIL}|{_LEAD}(?:update|upgrade) (?:everything|all) (?:that is |that's )?(?:installed|on (?:my|this) (?:pc|computer|laptop|mac)){_TAIL}|"
                  rf"{_LEAD}(?:bring|get) (?:all )?(?:of )?my {_APPS} up to date{_TAIL}|{_LEAD}(?:install|do|run|get) (?:all )?(?:the |my )?(?:app|program|software) updates{_TAIL}")
_WHICH = re.compile(rf"{_LEAD}(?:(?:tell me |show me )?(?:which|what)(?: of my)? {_APPS} (?:need|have|need an|have an|can be|want|are)(?: to be)? ?(?:updating|updated?|updates|upgrading|out of date|outdated|a new version)|"
                    rf"(?:are|do) (?:any(?: of)?|all(?: of)?) ?(?:my )?{_APPS} (?:need |have |are )?(?:out of date|outdated|updating|(?:an )?updates?|up to date)|"
                    rf"(?:are )?my {_APPS} (?:all )?up to date|(?:check|look) for (?:app|program|software) updates|(?:check|see) (?:if|whether) (?:any of )?my {_APPS} (?:need updating|need updates|are up to date)|"
                    rf"(?:are there |is there |any )+(?:app|program|software) updates?|(?:are there|is there) (?:any )?(?:updates?|an update) for my {_APPS})")
_ONE = re.compile(rf"{_LEAD}(?:update|upgrade) (?:my |the )?(?P<what>.+?){_TAIL}")
_STOP = re.compile(rf"(?:stop|cancel|abort|quit|call off)(?: the| that| all the| my)? (?:install(?:s|ing|ation|ations)?|updat(?:e|es|ing)|app updates?|download(?:ing)? and install(?:ing)?)(?: (?:it|them|that|those|my {_APPS}|the {_APPS}|{_APPS}|everything))?")
_HOW = re.compile(rf"(?:how(?:'s| is| are) (?:the |that |my |those )?(?:install(?:ation|ing|s)?|(?:app |software )?updat(?:e|es|ing))(?: of .+)?(?: (?:going|coming along|doing|getting on))?|"
                  rf"(?:is|are|has|have) (?:it|they|that|the {_APPS}|everything|the install(?:ation)?|the updates?|(?P<name>.{{2,40}})) (?:finished installing|done installing|installed|finished updating|done updating|updated)(?: yet)?|what are you (?:installing|updating))")
_IDLE = re.compile(rf"(?:stop|cancel|abort) (?:the |that |all the |my )?(?:installing|install(?:s|ation|ations)?|app updates?|updating (?:my |the )?{_APPS})(?: (?:it|them|that|{_APPS}|everything))?|how(?:'s| is| are) (?:the |that |my )?(?:install(?:ation|ing|s)?|app updates?)(?: (?:going|coming along|doing|getting on))?")
AT_IT = "Installing and updating apps is only for when you're at the computer, as it may ask you for permission."
# After "install" or "update" these aren't programs, or are something of his own with a feature that sees to it.
_NOT_ONE = re.compile(r"^(?:(?:a|an|some|any|every|all|it|that|this|them|those|these|one|you|your|yourself|jarvis|his|her|me|everything|something|windows|macos|updates?|version|versions|latest|newer|newest)(?: |$)|(?:the |my )?(?:latest|new|newest|last|next) )|"
                      r"\b(?:updates?|versions?|skills?|tricks?|plug-?ins?|extensions?|packages?|drivers?|fonts?|themes?|mods?|voices?|models?|yourself|jarvis|pipelines?|routines?|playlists?|calendar|notes?|essays?|documents?|spreadsheets?|slides|"
                      r"reminders?|lists?|trackers?|memory|vaults?|settings|contacts?|status|profile|password|file|folder|ias?|drafts?|timetable|schedule|plans?|friends?|phone|iphone|ipad|watch|laptop|macbook|computer|pc|mac|requirements|dependenc(?:y|ies)|modules?|librar(?:y|ies)|pip|npm)\b|"
                      r" (?:with|from|using|via|in (?:my|the|a)|for (?:my|the|our|his|her|their)) |^code$")
_OUT = re.compile(r"(?:(?:yes|yeah|yep|okay|ok|sure|no|but|and|please) )*(?P<how>all but|everything but|everything except|all except|not|leave out|leave|skip|except|without|don't update|do not update|(?:update |do )?(?:only|just)) (?:(?:update|do) )?(?P<what>.+?)(?: alone| out| please)*")
_DONT = re.compile(r"(?:(?:no|actually|wait|please) )*(?:don't|do not|never|not) (?:install|update|do|get) (?:it|them|that|those|any(?: of them)?|anything|any of it)(?: (?:please|now|then|yet))*")
_GO = re.compile(r"(?:(?:yes|yeah|yep|ok|okay|sure|please) )*(?:install|update|do|get) (?:it|them|that|those|all of them|them all|that one|the lot)(?: (?:please|now|then|all))*")

# A yes made of anything else as well may be to one of them only.
_YES_WORDS = set("yes yeah yep yup ye aye sure ok okay please do it them all of that those one update install get go ahead for now then thanks thank you jarvis course absolutely definitely fine sounds good great just everything the "
                 "lot alright right apps app my perfect both and i i'm we want would like to certainly accept correct lovely cheers mate sir well by means why not will be".split())

# Left alone when everything is updated: what he is running on, and what keeps itself up to date in a way winget would only get in the way of.
_HIS = re.compile(r"Python\..+|OpenJS\.NodeJS.*|Anthropic\.ClaudeCode.*|OpenAI\.Codex.*|claude-code.*|codex(?:@.*)?", re.I)
_ITSELF = re.compile(r"Microsoft\.(?:Office|Edge|EdgeWebView2Runtime|OneDrive|Teams|AppInstaller)(?:\..+)?|microsoft-(?:office|edge|teams).*|onedrive", re.I)
_OFFICE = ("winword.exe", "excel.exe", "powerpnt.exe", "outlook.exe", "onenote.exe")


def _names(items: list[str], most: int = 0) -> str:
    if most and len(items) > most:
        items = [*items[:most], f"{len(items) - most} more"]
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def _apps(n: int) -> str:
    return "one app" if n == 1 else f"{n} apps"


def called(app: App) -> str:
    """Its name to be said: "Mozilla Firefox (en-US)" is Mozilla Firefox."""
    name = _safe(re.sub(r"\s*\([^)]*\)", "", app.name))[:60].strip() or app.id
    return name[:1].upper() + name[1:] if name.islower() else name


def _flat(said: str) -> str:
    """An answer without its commas and capitals."""
    return _bare(plain(said))


def _bare(said: str) -> str:
    """The same with every word he heard: plain() leaves out a "just", which is all there is to "yes, just Obsidian"."""
    return " ".join(re.sub(r"[,.!?;:]+(?=\s|$)", " ", said.casefold().replace("’", "'")).split())


def _safe(text: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f`*_\[\]<>|\u202a-\u202e\u2066-\u2069]", " ", text).strip()


def _whose(app: App) -> str:
    """ "OBS Studio, by OBSProject". Not "Discord, by Discord"."""
    maker = _safe(app.publisher)[:40].strip()
    return called(app) + (f", by {maker}" if maker and norm(maker) not in norm(app.name) and norm(app.name) not in norm(maker) else "")


def _split(what: str) -> list[str]:
    return [p for p in (re.sub(r"^(?:the|my|also|both) (?!.*\bnotes\b)", "", s.strip()).removesuffix(" app").strip() for s in re.split(r"\s*,\s*(?:and )?|\s+and\s+|\s+plus\s+", what)) if p]


class AppManager:
    def __init__(self, brain, installer: Installer, now=time.time):
        self.brain, self.hands, self.installer, self.now = brain, brain.actions, installer, now
        self.ready = None   # the voice loop says what came of something slow, once he is free (main.py)
        self.card: dict | None = None
        self.stop = threading.Event()
        self.busy = ""      # "installing" or "updating", while he is
        self.at: tuple = ()  # (which of them, how many, its name)
        self.doing: list[str] = []
        self.look = app_running.look

    # ---------- what is asked ----------
    def understand(self, text: str) -> tuple | None:
        text = after_preface(text)
        t = plain(text).casefold().replace("’", "'").strip(" .!?")
        t = re.sub(r"[!?]", "", " ".join(t.split()))
        if self.busy and _STOP.fullmatch(t):
            return ("stop",)
        if self.busy and (m := _HOW.fullmatch(t)) and (not m["name"] or norm(m["name"]) in {norm(n) for n in self.doing}):
            return ("how",)
        if not self.busy and _IDLE.fullmatch(t):
            return ("idle",)
        if _WHICH.fullmatch(t):
            return ("which",)
        if _ALL.fullmatch(t):
            return ("all",)
        # plain() may drop the comma in "OBS, Discord and VLC", and it is what tells them apart
        whole = re.sub(r"[!?]", "", " ".join(text.casefold().replace("’", "'").split())).strip(" .")
        if (m := _INSTALL.fullmatch(whole)) or (m := _INSTALL.fullmatch(t)):
            names = _split(m["what"])
            if ANOTHER_STEP.search(m["what"]) or any(_NOT_ONE.search(n) or len(n.split()) > 6 for n in names) or not names:
                return None
            return "install", names[:MOST], bool(m["open"])
        if m := _DOWNLOAD.fullmatch(t):
            names = _split(m["what"])
            if names and not re.search(r"\bmy\b", m["what"]) and all(n in _PROGRAMS for n in names):
                return "install", names[:MOST], bool(m["open"])
        if m := _ONE.fullmatch(t):
            what = m["what"].removesuffix(" app")
            if ANOTHER_STEP.search(what) or _NOT_ONE.search(what) or len(what.split()) > 5 or not self._is_app(what):
                return None
            return "one", what
        return None

    def _is_app(self, what: str) -> bool:
        """ "Update Discord", and not "update Omar": it goes by the programs that are here."""
        for name in dict.fromkeys((what, ALIASES.get(what, what))):
            try:
                found = self.hands.pc.resolve(name)
            except (ActionError, OSError, AttributeError):
                continue
            if found and found[0] == "app" and norm(name) in norm(found[1]):
                return True
        return False

    def answers(self, text: str) -> bool:
        """Whether that is the answer to his own question."""
        p = self.hands.pending if self.hands.awaiting() else None
        return bool(p and p.about == ABOUT and p.answer and p.answer(text))

    def handle(self, text: str) -> str | None:
        asked = self.understand(text)
        if asked is None:
            return None
        self.card = None
        if asked[0] == "how":
            return self.progress()
        if asked[0] == "idle":
            setup = getattr(self.brain, "new_pc", None)
            return setup.how_far() if setup and setup.busy() else "I'm not installing anything just now."
        if self.brain.away_speaker or self.brain.on_schedule and asked[0] not in ("which", "all"):
            return AT_IT
        if self.brain.on_schedule:  # "every Sunday, update my apps": he looks, and leaves the yes to them
            return self._work(self._updates, lambda ups, still: self._only_told(ups) or "Your apps are all up to date.", "I'm checking your apps for updates.")
        if asked[0] == "stop":
            self.stop.set()
            return "I'll stop. If one is being set up already, that has to finish first, so that it isn't left half done."
        if self.busy:
            return f"I'm still {self.busy} apps. {self.progress()}"
        self.hands.moved_on()
        self.hands.trace, self.hands.heard = [], text
        if asked[0] == "install":
            names = asked[1]
            download = bool(re.search(r"\bdownload\b", text, re.I)) and not re.search(r"\binstall\b", text, re.I)

            def offer(found, still):
                if not still:
                    return self._only_found(found)
                question = self._offer(names, found, asked[2])
                pending = self.hands.pending
                if download and pending and pending.about == ABOUT:
                    # A request for a download is not standing permission to install.
                    pending.allow, pending.themselves = "", True
                    change = pending.adjust

                    def confirm(said):
                        if self.hands._locked() or self.brain._from_elsewhere() or self.brain.perhaps_not_me:
                            return AT_IT
                        if confirm_reply(said, False, question, pending.lightly) == "yes" and not set(_bare(said).split()) <= _YES_WORDS:
                            return question
                        return change(said) if change else None

                    pending.adjust = confirm
                return question

            return self._work(lambda: self._look_up(names), offer, f"I'm looking for {_names(names)} in the official list.")
        if asked[0] == "one":
            return self._work(self._updates, lambda ups, still: self._one(asked[1], ups) if still else self._only_one(asked[1], ups), f"I'm checking {asked[1]} for an update.")
        return self._work(self._updates, lambda ups, still: self._everything(ups, asked[0] == "which") if still else self._only_told(ups), "I'm checking your apps for updates.")

    def progress(self) -> str:
        if not self.busy or not self.at:
            return "I'm not installing anything just now."
        i, n, name = self.at
        return f"I'm {self.busy} {name}" + (f", number {i} of {n}." if n > 1 else ".")

    # ---------- slow things, while he carries on ----------
    def _work(self, job, finish, meanwhile: str):
        """job() beside everything else, and then what finish(result, still) says. still: nothing else has been asked for since, so it may put a question."""
        group, complete, told = self.brain.deeds.group, threading.Event(), threading.Event()
        came: list = []
        later = False

        def said(late: bool) -> str:
            got = came[0]
            if isinstance(got, ActionError):
                return str(got)
            if isinstance(got, Exception):
                self.hands.trace.append({"error": f"{got.__class__.__name__}: {got}"})
                return f"I stopped working on the apps. {failures.caught(got)}"
            still = not late or group == self.brain.deeds.group and (not self.hands.awaiting() or self.hands.pending.parked)
            return finish(got, still)

        def work():
            try:
                came.append(job())
            except Exception as e:
                came.append(e)
            complete.set()
            if not told.wait(30):
                return
            if later and self.ready:
                self.ready(lambda: self._shown(said(True)))

        threading.Thread(target=work, name="apps", daemon=True).start()
        later = not complete.wait(QUICK if self.ready else 60)
        told.set()
        if later and not self.ready:
            return "The app check took too long. Check the result before trying again."
        return meanwhile if later else said(False)

    def _shown(self, said: str) -> str:
        """For what is said later: its card goes up by itself, as no reply takes it along."""
        if self.card and self.brain.stage:
            self.brain.stage.put_up(**self.card)
        return said

    # ---------- installing ----------
    def offer(self, name: str, why: str, after: str) -> str | None:
        """Ask whether to install a program that something else of his needs. A yes installs the one that is certainly called that, and `after`
        says what comes next. None when he can't install anything from where they are."""
        if self.brain.away_speaker or self.brain.on_schedule or self.busy or not self._can():
            return None
        note = "Homebrew" if self.installer.mac else "winget"
        self.card = {"title": f"To install: {name}", "text": f"{note} fetches it from its maker and checks it before it runs. A yes also accepts its licence.\n\nAfter that: {after}"}
        if self.brain.stage:
            self.brain.stage.put_up(**self.card)

        def go():
            return self._work(lambda: self._look_up([name]), found, f"I'm getting {name}. I'll tell you when it's there.")

        def found(got: list, still: bool) -> str:
            _, apps, exact = got[0]
            if exact and len(apps) == 1:
                return self._install(apps, True, after)
            return self._offer([name], got, True) if still else self._only_found(got)
        return self._yes_to(f"{why} Shall I install it?", go, f"Install {name}, and accept its licence", sure=False, one=True)  # not sure: they asked for something else, so "always allow" doesn't answer this one

    def _can(self) -> bool:
        try:
            self.installer.tool()
        except ActionError:
            return False
        return True

    def _look_up(self, names: list[str]) -> list[tuple[str, list[App], bool]]:
        """For each name: what it could be, and whether one of those is certainly called that."""
        self.installer.tool()  # without winget or Homebrew there is no point
        found = []
        for name in names:
            exact = self.installer.catalogue.find(name)
            found.append((name, exact or self.installer.catalogue.like(name), bool(exact)))
        return found

    @staticmethod
    def _only_found(found: list) -> str:
        """They have gone on to something else since, so nothing is asked."""
        there = [called(apps[0]) for _, apps, exact in found if exact]
        return f"By the way, I found {_names(there)}. Say “install {_names([n for n, _, exact in found if exact])}” when you want {'it' if len(there) == 1 else 'them'}." if there else (
            f"By the way, I couldn't find {_names([n for n, _, _ in found])} in the official list, so I've installed nothing.")

    def _offer(self, names: list[str], found: list, then_open: bool) -> str:
        if len(names) == 1:
            _, apps, exact = found[0]
            if not apps:
                return f"I can't find {names[0]} in the official list of apps" + ("" if self.installer.mac else " or the Microsoft Store") + ", so I've installed nothing. Its own website may have it."
            if len(apps) > 1:
                return self._which(names[0], apps, exact, then_open)
            if not exact:
                return self._ask([apps[0]], f"Nothing there is called {names[0]}. The nearest is {_whose(apps[0])}. Shall I install that?", then_open, sure=False)
            found = f"I found {_whose(apps[0])}, from {apps[0].where}."
            question = "Shall I install it and open it?" if then_open else "Shall I install it?"
            return self._ask(apps, f"{found} {question}", then_open, sure=apps[0].source != "msstore")
        sure = list({(apps[0].source, apps[0].id): apps[0] for _, apps, exact in found if exact and len(apps) == 1}.values())
        left = [n for n, apps, exact in found if not (exact and len(apps) == 1)]
        tail = f"I'm not sure what you mean by {_names(left)}, so ask me for {'that' if len(left) == 1 else 'those'} separately. " if left else ""
        if not sure:
            return tail.strip()
        return self._ask(sure, f"I found {_names([called(a) for a in sure])}. {tail}Shall I install {'it' if len(sure) == 1 else 'them'}?", then_open, sure=all(a.source != "msstore" for a in sure))

    def _which(self, name: str, apps: list[App], exact: bool, then_open: bool) -> str:
        lead = f"There's more than one {name}" if exact else f"Nothing there is called just {name}, but there's something close"
        self._list(apps, "Which one?")
        question = f"{lead}: {'; '.join(_whose(a) for a in apps[:-1])}; or {_whose(apps[-1])}. Which one shall I install?"

        def answer(said: str):
            t = re.sub(r"^(?:(?:yes|the|one|install|i mean|i meant|it's|just) )+|(?: (?:one|please|then))+$", "", _flat(said))
            place = {"first": 0, "1": 0, "second": 1, "2": 1, "third": 2, "3": 2, "last": len(apps) - 1}.get(t)
            if place is None:
                fits = [i for i, a in enumerate(apps) if norm(t) and norm(t) in (norm(called(a)), norm(a.publisher), norm(a.publisher + called(a)), norm(f"{called(a)} by {a.publisher}"), norm(f"by {a.publisher}"))]
                place = fits[0] if len(fits) == 1 else None
            if place is None or place >= len(apps):
                return None
            return lambda: AT_IT if self.brain.away_speaker else self._install([apps[place]], then_open)

        self.hands._ask(question, lambda: "", about=ABOUT)
        self.hands.pending.answer, self.hands.pending.needs = answer, True
        return question

    def _list(self, apps: list[App], title: str):
        rows = [f"- **{_safe(called(a))}**{f' {_safe(a.version)}' if a.version else ''} · {_safe(a.publisher) or '-'} · {a.where} (`{a.id}`)" for a in apps]
        note = "winget fetches each file from its maker and checks it before it runs. A yes also accepts the app's licence. Windows may ask you for permission."
        if self.installer.mac:
            note = "Homebrew fetches each file from its maker and checks it before it is used."
        self.card = {"title": title, "text": "\n".join([*rows, "", note])}

    def _ask(self, apps: list[App], question: str, then_open: bool, sure: bool = True) -> str:
        self._list(apps, "To install")
        return self._yes_to(question, lambda: self._install(apps, then_open), "Install, and accept the licence of: " + "; ".join(f"{called(a)} ({a.id}, {a.where})" for a in apps), sure, one=len(apps) == 1)

    def _yes_to(self, question: str, run, detail: str, sure: bool = True, adjust=None, one: bool = False) -> str:
        """one: there is only one program in it, so a yes in any words is to that."""
        lightly = "any" if one else ""
        if sure:
            self.hands._ask(question, run, about=ABOUT, detail=detail, allow="install", lightly=lightly)
        else:
            self.hands._ask(question, run, about=ABOUT, detail=detail, lightly=lightly)
        self.hands.pending.answer = lambda said: run if _GO.fullmatch(_flat(said)) and not self.brain.away_speaker else None

        def change(said: str):
            if self.brain.away_speaker and confirm_reply(said, False, question, lightly) == "yes":
                return AT_IT
            if _DONT.fullmatch(_flat(said)):
                self.hands._drop_pending()
                return "Very well, I've left it."
            changed = adjust(said) if adjust else None
            if changed is None and not one and confirm_reply(said, False, question, lightly) == "yes" and not set(_bare(said).split()) <= _YES_WORDS:
                return f"I'm not sure that was a yes to all of it. {question}"
            return changed

        self.hands.pending.adjust = change
        return question

    def _install(self, apps: list[App], then_open: bool, after: str = "") -> str:
        return self._run("installing", apps, self.installer.install, lambda done, still: self._installed(done, then_open and (still or bool(after)), after),
                         f"I'm installing {_names([called(a) for a in apps], 3)}. I'll tell you when {'it' if len(apps) == 1 else 'they'}{chr(39)}{'s' if len(apps) == 1 else 're'} there."
                         + ("" if self.installer.mac else " If Windows asks for permission, that's me."))

    def _run(self, doing: str, apps: list[App], do, finish, meanwhile: str) -> str:
        if self.busy:
            return f"I'm still {self.busy} apps. {self.progress()}"
        self.busy, self.at, self.doing = doing, (), [n for a in apps for n in (a.name, called(a))]
        self.stop.clear()

        def job():
            done = []
            try:
                for i, app in enumerate(apps, 1):
                    if self.stop.is_set():
                        done.append(Result(app, STOPPED))
                        continue
                    self.at = (i, len(apps), called(app))
                    try:
                        done.append(do(app, self.stop))
                    except ActionError as e:
                        done.append(Result(app, FAILED, str(e).rstrip(".")))
            finally:
                self.busy, self.at = "", ()
            try:
                self.hands.pc.refresh_apps()  # so that "open OBS" finds it
            except (ActionError, OSError, AttributeError):
                pass
            return done
        return self._work(job, finish, meanwhile)

    def _installed(self, done: list[Result], then_open: bool, after: str = "") -> str:
        new = [r for r in done if r.status in (DONE, RESTART)]
        self._note("installed", new)
        said = [f"{_names([called(r.app) for r in new])} {'is' if len(new) == 1 else 'are'} installed."] if new else []
        if there := [called(r.app) for r in done if r.status == THERE]:
            said.append(f"{_names(there)} {'was' if len(there) == 1 else 'were'} here already.")
        said += self._trouble(done, "install")
        if then_open:
            for r in done:
                if r.status in (DONE, THERE):
                    try:
                        self.hands.pc.open(called(r.app))
                    except (ActionError, OSError) as e:
                        said.append(f"But I couldn't open {called(r.app)}: {str(e)[:120]}")
        self._outcome(done, "Installed")
        if after and any(r.status in (DONE, THERE) for r in done):
            said.append(after)
        return " ".join(said)

    def _trouble(self, done: list[Result], verb: str) -> list[str]:
        said = []
        if again := [called(r.app) for r in done if r.status == RESTART]:
            said.append(f"Restart the computer to finish {_names(again, 3)}.")
        failed = [r for r in done if r.status == FAILED]
        if len(failed) == 1:
            said.append(f"I couldn't {verb} {called(failed[0].app)}: {failed[0].why}.")
        elif failed:
            said.append(f"I couldn't {verb} {_names([called(r.app) for r in failed], 3)}. The reasons are on my display.")
        if stopped := [called(r.app) for r in done if r.status == STOPPED]:
            said.append(f"I stopped before {_names(stopped, 3)}.")
        return said

    def _outcome(self, done: list[Result], title: str, left: list[tuple[str, str]] = ()):
        words = {DONE: "done", RESTART: "done, once the computer is restarted", THERE: "nothing to do", STOPPED: "stopped"}
        rows = [f"- **{_safe(called(r.app))}**: {words.get(r.status) or r.why}" for r in done] + [f"- **{_safe(n)}**: left alone, {why}" for n, why in left]
        self.card = {"title": title, "text": "\n".join(rows)} if len(rows) > 1 or any(r.status == FAILED for r in done) else None

    def _note(self, did: str, done: list[Result]):
        if done:
            how = "you can take it off in your Applications folder" if self.installer.mac else "Windows' settings take an app off again, under Installed apps"
            self.brain.deeds.did(f"{did} {_names([called(r.app) for r in done], 4)}", why=how if did == "installed" else "an older version of an app isn't kept")

    # ---------- updating ----------
    def _updates(self) -> list[Update]:
        return self.installer.updates()

    def _state(self, app: App, look=None) -> str:
        """Whether it is open now. An update would close it, whatever was in it."""
        if _ITSELF.fullmatch(app.id) and "office" in app.id.lower():
            names = [n.removesuffix(".exe") for n in _OFFICE]
        else:
            last = app.id.split(".")[-1]
            names, maker = [called(app), re.sub(r"(?<=[a-z])(?=[A-Z])", " ", last), last], app.publisher
            if maker and norm(maker) not in ("microsoft", "google", "apple") and norm(maker) in norm(app.name):
                names.append(maker)  # "Jellyfin Server" runs as jellyfin.exe
        failed = False
        for name in dict.fromkeys(names):
            try:
                if self.hands.pc.running(name):
                    return OPEN
            except (ActionError, OSError, AttributeError, ImportError):
                failed = True
        look = look or self.look()
        if look is None:
            return UNKNOWN
        bundle = next((b for b, a in self.installer.catalogue.by_bundle().items() if a.id == app.id), "") if app.source == "brew" else ""
        state = look.at(app, bundle)
        return UNKNOWN if failed and state == SHUT else state

    def _left(self, u: Update, look=None) -> str:
        """Why it is left alone when everything is updated, or ""."""
        if _HIS.fullmatch(u.app.id):
            return "as I may be running on it"
        if u.by_itself or _ITSELF.fullmatch(u.app.id):
            return "as it updates itself"
        return "as it's open" if self._state(u.app, look) == OPEN else ""

    def _only_told(self, ups: list[Update]) -> str:
        """They have gone on to something else since, so nothing is asked."""
        return f"By the way, {_apps(len(ups))} can be updated. Say “update all my apps” when you like." if ups else ""

    def _everything(self, ups: list[Update], only_asked: bool) -> str:
        if not ups:
            return "All your apps are up to date, as far as I can tell."
        look = self.look()
        sorted_out = [(u, self._left(u, look)) for u in sorted(ups, key=lambda u: called(u.app).casefold())]
        return self._plan([u for u, why in sorted_out if not why], [(u, why) for u, why in sorted_out if why])

    def _plan(self, ups: list[Update], left: list[tuple[Update, str]], sure: bool = True) -> str:
        look = self.look()
        unsure = [u for u in ups if self._state(u.app, look) == UNKNOWN]
        rows = [f"- **{_safe(called(u.app))}** {_safe(u.app.version)} → {_safe(u.to)}{' (I can’t tell whether it is open)' if u in unsure else ''}" for u in ups]
        if left:
            rows += ["", "Left alone:", *[f"- **{_safe(called(u.app))}**: {why}" for u, why in left]]
        if ups:
            rows += ["", "Say yes, or “not Obsidian” to leave one out, or “only Obsidian”. A yes also accepts the apps' licences."]
        self.card = {"title": "App updates", "text": "\n".join(rows)}
        open_now = [called(u.app) for u, why in left if why == "as it's open"]
        aside = f" I'd leave {_names(open_now, 3)} alone, as {'it is' if len(open_now) == 1 else 'they are'} open." if open_now else ""
        if not ups:
            return (f"{_names([called(u.app) for u, _ in left], 3)} {'has' if len(left) == 1 else 'have'} an update, but I'd leave {'it' if len(left) == 1 else 'them'} alone. "
                    "Why is on my display." + (" Close what's open and ask me again." if open_now else ""))
        n = len(ups)
        if unsure:
            aside += f" I can't tell whether {_names([called(u.app) for u in unsure], 3)} {'is' if len(unsure) == 1 else 'are'} open, so save your work there first."
        question = f"{_names([called(u.app) for u in ups], 3)} {'has' if n == 1 else 'have'} an update.{aside} Shall I update {'it' if n == 1 else 'them'}?"

        def adjust(said: str):
            m = _OUT.fullmatch(_bare(said))
            if not m:
                return None
            names = _split(m["what"])
            hit = [u for u in ups if any(self._means(name, u.app) for name in names)]
            if not hit or not all(any(self._means(name, u.app) for u in ups) for name in names):
                return None
            only = m["how"].endswith(("only", "just"))
            keep = [u for u in ups if (u in hit) == only]
            self.hands._drop_pending()
            if not keep:
                return "Then I've left them all as they are."
            asked = self._plan(keep, [*left, *((u, "as you said") for u in ups if u not in keep)], sure)
            return self._shown(asked)

        return self._yes_to(question, lambda: self._update(ups, left), "Update: " + "; ".join(f"{called(u.app)} ({u.app.id})" for u in ups), sure=sure and not unsure, adjust=adjust)

    @staticmethod
    def _means(name: str, app: App) -> bool:
        want = norm(ALIASES.get(name, name))
        return bool(want) and (norm(app.name) == want or set(re.findall(r"\w+", ALIASES.get(name, name))) <= set(re.findall(r"\w+", app.name.casefold())) or norm(app.id.split(".")[-1]) == norm(name))

    def _one(self, name: str, ups: list[Update]) -> str:
        hits = [u for u in ups if self._means(name, u.app)]
        exact = [u for u in hits if norm(u.app.name) == norm(ALIASES.get(name, name))]
        hits = exact or hits
        if not hits:
            return f"There's no update for {name} that I can see. Some apps only update themselves."
        if len(hits) > 1:
            return self._everything(hits, False)
        app = hits[0].app
        if _HIS.fullmatch(app.id):
            return f"I may be running on {called(app)}, so I'd rather not change it under myself. Shut me down first and update it by hand."
        state = self._state(app)
        if state == OPEN:
            return f"{called(app)} is open, and updating would close it. Close it and ask me again."
        if not exact or state == UNKNOWN:  # something else of nearly that name, or one that may be in use
            return self._plan(hits, [], sure=False)
        return self._update(hits, [])

    def _only_one(self, name: str, ups: list[Update]) -> str:
        hits = [u for u in ups if self._means(name, u.app)]
        return f"By the way, there's an update for {_names([called(u.app) for u in hits], 3)}. Say “update {name}” when you want it." if hits else f"By the way, there's no update for {name} that I can see."

    def _update(self, ups: list[Update], left: list[tuple[Update, str]]) -> str:
        opened: list[tuple[str, str]] = []

        def do(app: App, stop):
            if self._state(app) == OPEN:  # since the list was made
                opened.append((called(app), "as it's open"))
                return Result(app, THERE)
            return self.installer.update(app, stop)

        def finish(done: list[Result], still: bool) -> str:
            skipped = {n for n, _ in opened}
            done = [r for r in done if called(r.app) not in skipped]
            new = [r for r in done if r.status in (DONE, RESTART)]
            self._note("updated", new)
            said = []
            if new:
                said.append(f"{called(new[0].app)} is up to date now." if len(new) == 1 else f"I've updated {_names([called(r.app) for r in new]) if len(new) < 4 else _apps(len(new))}.")
            elif not any(r.status in (FAILED, STOPPED) for r in done) and not skipped:
                said.append("There was nothing to update after all.")
            if skipped:
                said.append(f"I left {_names(sorted(skipped), 3)} alone, as you have {'it' if len(skipped) == 1 else 'them'} open.")
            said += self._trouble(done, "update")
            self._outcome(done, "App updates", [*[(called(u.app), why) for u, why in left], *opened])
            return " ".join(said)

        n = len(ups)
        return self._run("updating", [u.app for u in ups], do, finish, f"I'm updating {called(ups[0].app) if n == 1 else _apps(n)}. I'll tell you when that's done."
                         + ("" if self.installer.mac else " If Windows asks for permission, that's me."))


def _nothing(*a, **k):
    raise OSError("nothing is fetched or started here")


def make_app_manager(cfg, brain, native: bool):
    if not (cfg.raw.get("app_manager") or {}).get("enabled", True) or not brain.actions:
        return None
    folder = Path(cfg.path(cfg.codex.get("workspace", "./workspace"))) / "app_lists"
    if native:
        return AppManager(brain, Installer(Catalogue(folder, mac=IS_MAC)))
    return AppManager(brain, Installer(Catalogue(folder, mac=IS_MAC, fetch=_nothing, store=_nothing), run=_nothing, tool="none"))
