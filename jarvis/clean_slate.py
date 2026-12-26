"""The clean slate protocol: "clean slate protocol" closes what is open, clears the junk, tidies the desktop and ends in fireworks.

He shows the whole of it first and does none of it before a yes. "Leave Word open", "just the windows" and the like change it.

- Windows are asked to close, as their X does, never made to, and only once it is written down how to open them again (held_place.py). One
  stays, out of the way, when something could be lost with it: work that isn't saved, a private window, a page with something typed into it,
  a program that may be in the middle of something. One that asks a question of its own is left for the user to answer.
- Junk (clean_junk.py) goes to the bin, and nowhere past it. The loose files on the desktop go into folders there.
- "Undo that" brings back all of it, "bring it all back" the windows.

Not in the middle of a game, and only for someone at this computer, who can see the list. No model calls."""
from __future__ import annotations

import os
import re
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

from . import clean_junk
from .actions.pc import ActionError
from .actions.windows import BROWSERS
from .actions.yes_no import confirm_reply
from .downloads_card import say_names
from .file_jobs import _big
from .file_moves import BIN
from .held_place import HeldPlace, _doc_name
from .personality import normalize
from .tab_cleaner import label, plain_answer
from .tab_plan import address
from .whats_open import _OFFICE
from .workspaces import _and, called

_KEY = "clean-slate"
CLOSING = 6.0      # seconds the windows get to be gone in, before they count as open
FIREWORKS = 16     # seconds of them, as in fireworks.js
KEEP_DAYS = 14     # how long a place is held that nobody asked for again, as long as "undo that" goes back

_GO = r"(?:activate|initiate|engage|start|begin|launch|run|execute|enable|trigger|commence|do|give me|time for|it's time for|let's do|let's have)"
_LEAD = re.compile(r"^(?:(?:please|now|ok|okay|alright|right|so|and|then|hey|jarvis|can you|could you|will you|would you) )+")
_TAIL = re.compile(r"(?: (?:please|now|then|jarvis|for me|sir))+$")
_START = re.compile(rf"(?:{_GO} )?(?:the |a |my )?clean slate(?: protocol)?|give me a (?:fresh|clean|clear|empty) desktop|close everything and (?:clear|clean up|bin|delete) (?:the |my )?(?:junk|rubbish|mess)")
_SHOW = re.compile(r"(?:show me|let me see|let's see|let's have|set off) (?:the |your |some )?fireworks(?: again)?")
_STOP = re.compile(r"(?:stop|cancel|abort|call off|halt)(?: (?:it|that|the (?:clean slate|protocol|clean slate protocol)|clean slate(?: protocol)?))?|wait")
_BACK = re.compile(r"bring (?:it all|everything|(?:all )?my windows) back")

_LEAVE = r"(?:leave|keep|spare|don't (?:close|touch|delete|bin|move|sort|clear|include)|not|skip|without|except(?: for)?|but not)"
_ONLY = r"(?:just|only)(?: (?:close|clear|delete|bin|sort|do))?"
_BUT = re.compile(r"^(?:(?:yes|yeah|yep|ok|okay|sure|no|but|and|actually|do it|go ahead|please) )+(?=\S)")
_WINDOWS_ = r"(?:the |my |all the )?(?:windows?|apps?|programs?)"
_JUNK_ = r"(?:the |my |any )?(?:junk|files?|rubbish|trash|downloads?(?: folder)?)"
_DESKTOP_ = r"(?:the |my )?desktop(?: files| folder)?"

# Closed without a word, these take along what runs in them.
_RUNS = {"windowsterminal", "cmd", "powershell", "powershellise", "pwsh", "conhost", "openconsole", "weztermgui", "alacritty", "mintty", "putty", "terminal", "iterm", "iterm2", "warp", "kitty", "ghostty",
         "code", "codeinsiders", "visualstudiocode", "cursor", "windsurf", "claude", "codex", "devenv", "python", "pythonw", "java", "javaw", "idea64", "idea", "pycharm64", "pycharm",
         "webstorm64", "clion64", "rider64", "goland64", "phpstorm64", "rubymine64", "rstudio", "studio64", "matlab"}
_CALLS = {"zoom", "teams", "msteams", "discord", "webex", "slack", "skype", "facetime"}
_BUSY = {"obs64", "obs32", "obs", "streamlabsobs", "streamlabsdesktop", "bandicam", "camtasia", "handbrake", "adobemediaencoder", "vmware", "vmplayer", "virtualbox", "virtualboxvm", "vmconnect", "mstsc",
         "windowsapp", "msiexec", "parallelsdesktop", "utm", "blender", "resolve"}
_SETUP = re.compile(r"setup|install|update|^unins", re.I)
_PERCENT = re.compile(r"(?<![\d.])\d{1,3}(?:[.,]\d+)? ?%")


def words(text: str) -> str:
    return _TAIL.sub("", _LEAD.sub("", normalize(text.replace("’", "'"))))


def asked(text: str, *, on: bool = False, held: bool = False) -> str | None:
    """start, show, stop or back. on: it is under way. held: there are windows to bring back."""
    t = words(text)
    return "stop" if on and _STOP.fullmatch(t) else "start" if _START.fullmatch(t) else "show" if _SHOW.fullmatch(t) else "back" if held and _BACK.fullmatch(t) else None


def _stem(exe: str) -> str:
    """ "ms-teams.exe" and "MS Teams" alike as "msteams"."""
    return re.sub(r"[^a-z0-9]", "", exe.lower().removesuffix(".exe"))


def _program(key: str) -> str:
    """The program in one of Windows' own names for an app: a path with # for \\, or "5319275A.WhatsAppDesktop_cv1g1gvanyjgm"."""
    last = re.split(r"[\\/#]", key)[-1]
    return _stem(last if last.lower().endswith(".exe") else last.split("_")[0].split(".")[-1])


@dataclass(frozen=True)
class Closing:
    window: object       # a windows.Window
    name: str            # "Essay in Word"
    app: str


@dataclass
class Slate:
    """What it would do. Changing it only ever takes something out."""
    closing: list[Closing]
    staying: list[tuple[str, str]]                      # what, and why it stays
    junk: list = field(default_factory=list)            # clean_junk.Junk
    loose: clean_junk.Loose = field(default_factory=clean_junk.Loose)

    def __bool__(self):
        return bool(self.closing or self.junk or self.loose.files)

    def without(self, what: str) -> Slate | None:
        """Leaving out what goes by this name: an app, a document or a file. None if nothing does."""
        t = re.sub(r"^(?:the|my) | (?:window|app|file|document|one|ones|folder)s?$", "", what).strip()
        if len(t) < 2:
            return None
        has = lambda name: bool(re.search(rf"\b{re.escape(t)}", normalize(name)))
        out = [c for c in self.closing if has(c.name) or has(c.app) or t in ("browser", "browsers", "tabs") and c.window.exe in BROWSERS]
        junk = [j for j in self.junk if has(j.path.name)]
        files = [f for f in self.loose.files if has(f[0].name)]
        if not (out or junk or files):
            return None
        return replace(self, closing=[c for c in self.closing if c not in out], staying=self.staying + [(c.name, "you asked me to leave it") for c in out],
                       junk=[j for j in self.junk if j not in junk], loose=clean_junk.Loose([f for f in self.loose.files if f not in files]))


def change(text: str, slate: Slate) -> Slate | str | None:
    """The plan as it is after "leave Word open" or "just the windows". What to say if that names nothing in it, None if it is no change at all."""
    t = _BUT.sub("", words(text))
    if re.fullmatch(rf"{_ONLY} {_WINDOWS_}|{_LEAVE} {_JUNK_}(?: alone| where (?:it is|they are))?(?: and {_DESKTOP_})?", t):
        only = t.startswith(("just", "only"))
        return replace(slate, junk=[], loose=clean_junk.Loose() if only or "desktop" in t else slate.loose)
    if re.fullmatch(rf"{_ONLY} {_JUNK_}", t):
        return replace(slate, closing=[], staying=[], loose=clean_junk.Loose())
    if re.fullmatch(rf"{_LEAVE} {_WINDOWS_}(?: open| alone)?", t):
        return replace(slate, closing=[], staying=[])
    if re.fullmatch(rf"{_LEAVE} {_DESKTOP_}(?: alone| as it is)?", t):
        return replace(slate, loose=clean_junk.Loose())
    m = re.fullmatch(rf"{_LEAVE} (.+?)(?: (?:open|alone|out|running|as it is|where it is))?", t)
    if not m or m[1] in ("it", "that", "them", "this", "everything", "it all", "now", "yet", "sure"):
        return None
    new = slate.without(m[1])
    if new is None and re.search(r" (?:open|alone|out)$", t):  # else it may be about anything: "not really", "skip this song"
        return f"I don't see {m[1]} in that list."
    return new


class CleanSlate:
    def __init__(self, brain, held: HeldPlace, tabs=None, *, user: str = "sir", outlook: bool = True):
        """held: a HeldPlace of its own, so that "hold my place" is left as it is. tabs: a WindowsTabs, None where a browser's pages can't
        be looked at before they go, so that its windows stay."""
        self.brain, self.held, self.tabs, self.user = brain, held, tabs, user
        self.tell = lambda text: print(f"\nJarvis: {text}\n")   # says something later, and
        self.monitor_on = lambda: None                          # both set by main
        self.look_for_junk = clean_junk.look
        self.apart = True          # on a thread of its own, as the windows take a while
        self.on = False
        self.lit = 0.0             # when the fireworks began
        self.wait = time.sleep
        self._slate: Slate | None = None   # what he last asked about
        self._thread: threading.Thread | None = None
        self._asked_in = ""        # the request it came from (deeds.py)
        self._stop = threading.Event()

    # ---------- what the user says ----------
    def handle(self, text: str) -> str | None:
        """What to say if `text` is about this, else None."""
        hands = self.brain.actions
        mine = hands.awaiting() and hands.pending.about == _KEY and not hands.pending.parked
        if mine and not self.on and (changed := hands.pending.adjust(text)) is not None:
            return changed
        what = asked(text, on=self.on, held=self._may_come_back())
        if what is None:
            return None
        hands.moved_on()
        if what == "stop":
            self._stop.set()
            return f"Stopping, {self.user}."
        if self.on:
            return f"I'm still at it, {self.user}. Say stop if you want me to leave the rest."
        why = self._not_now()
        if what == "show" and not why:
            return f"There you go, {self.user}." if self.fireworks() else f"I have no screen to show them on, {self.user}."
        if self._elsewhere() and what != "show":
            return "I'd want you at this computer for that, so you can see what goes first."
        if what == "back":
            return self._windows_back()
        if why:
            return f"Not {why}, {self.user}. Ask me again after it."
        try:
            slate = self.plan()
        except ActionError as e:
            return str(e)
        except (OSError, ImportError, RuntimeError):
            return f"I couldn't look at your windows just now, {self.user}."
        return self._review(slate)

    def _may_come_back(self) -> bool:
        """Whether "bring it all back" would be about this: not while he holds another place, or has just told of what was open before."""
        ws = self.brain.workspaces
        return bool(self.held.place and not (ws.held and ws.held.place) and not (ws.whats_open and ws.whats_open.asked("bring it all back")))

    def begin(self, text: str):
        """Once they have talked of something else, a "yes" is no longer for this."""
        hands = self.brain.actions
        p = hands.pending if hands else None
        if p and p.about == _KEY and not (self.brain.history and self.brain.history.last().endswith(p.question)):
            hands.moved_on()

    def answers(self, text: str) -> bool:
        """Whether this is a change to what he has just asked about."""
        p = self.brain.actions.pending if self.brain.actions.awaiting() else None
        return bool(p and p.about == _KEY and self._slate and change(text, self._slate) is not None)

    def heard(self, text: str):
        """Every word that is heard, before anything else takes it: "stop" also quietens him, and ends this."""
        if self.on and asked(text, on=True) == "stop":
            self._stop.set()

    def close(self):
        """Jarvis is shutting down: it stops where it is, with what it did written down."""
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(3)

    def _elsewhere(self) -> bool:
        b = self.brain
        return bool(b.away_speaker or b.on_schedule or b.perhaps_not_me)

    def _not_now(self) -> str:
        """Why not now, to follow "not"."""
        b = self.brain
        if game := b.gaming.playing if b.gaming else None:
            return f"in the middle of {game}"
        if b.stage and b.stage.presenting:
            return "while you're sharing your screen, as I couldn't show you the list first" if b.stage.shared else "in the middle of the show"
        if getattr(getattr(b.actions, "screen", None), "running", None) and b.actions.screen.running.is_set():
            return "while I'm working on your screen"
        if b.apps and b.apps.busy:
            return "while I'm installing something"
        if b.mods and b.mods.busy:
            return "while I'm adding a mod to your game"
        return ""

    # ---------- what there is ----------
    def plan(self) -> Slate:
        seen = self.held.see()
        closing, staying = self._sorted(seen)
        junk, loose = self.look_for_junk() if self.brain.stage else ([], clean_junk.Loose())  # nothing is deleted that couldn't be shown
        return Slate(closing, staying, junk, loose)

    def _sorted(self, seen) -> tuple[list[Closing], list[tuple[str, str]]]:
        """Which windows can go, and what stays and why."""
        entries, listens, closing, staying = {e["id"]: e for e in seen.entries}, self._listening(), [], []
        silent = set(getattr(getattr(self.held.open_docs, "__self__", None), "silent", ()))
        playing = self._plays()
        here = {w.id for w in seen.here}
        for w in seen.windows:
            e, app = entries.get(w.id), called(w)
            name = app if e is None or e["name"].casefold() == app.casefold() else f"{e['name']} in {app}"
            why = "it has the whole screen" if w.id not in here else self._watched(w) or self._why(w, e, seen, silent, listens, playing)
            if why:
                staying.append((name, why))
            else:
                closing.append(Closing(w, name, app))
        return closing, staying

    def _watched(self, w) -> str:
        """Whether a video plays in it that the user watches with a friend (watch_together.py). In a browser it may be behind another tab."""
        together = getattr(self.brain, "watch_together", None)
        room = together.room if together else None
        app = str(getattr(room.player, "app", "") or "").casefold() if room and room.state in ("starting", "on") else ""
        return f"you're watching something in it with {together._name(room)}" if app and w.exe and _stem(w.exe.casefold()) in app else ""

    def _why(self, w, e, seen, silent, listens, playing) -> str:
        """Why this window stays, "" if it can go."""
        stem, short, doc = _stem(w.exe), _stem(w.exe.split(".")[0]), seen.papers.get(w.id)
        if e is None:
            return "it's private, or I couldn't tell how to open it again"
        if w.id in seen.starred or doc and doc.changed:
            return "it isn't saved"
        if program := _OFFICE.get(w.exe):
            if program in silent or not doc and _doc_name(w.title).casefold() != program.casefold():
                return "I can't tell whether it's saved"
        if any(p.startswith(short) or stem.startswith(p) for p in listens):  # "whatsapp.root.exe" is WhatsAppDesktop there
            return "there may be a call on in it" if listens is _CALLS else "it's using your microphone or camera"
        if stem == "outlook":
            return "your new mail reaches me through it"
        if stem == "spotify" and playing:
            return "it's playing"
        if stem in _RUNS:
            return "something may be running in it"
        if stem in _BUSY or _SETUP.search(stem) or w.exe not in BROWSERS and _PERCENT.search(w.title) or stem in ("explorer", "finder") and e["kind"] != "folder":
            return "it may be in the middle of something"
        if w.exe in BROWSERS or w.exe == "safari.exe":
            if e["kind"] not in ("page", "file"):
                return "I can't tell what's in it"
            if self.tabs is None or w.exe not in BROWSERS:
                return "I can't check its pages for things you've typed"
        elif e["kind"] == "app" and re.search(r"\.[A-Za-z]\w{1,4}$", e["name"]):
            return "I can't tell where its file is"
        return ""

    def _listening(self) -> set[str]:
        """The programs that have the microphone or the camera now, as in a call."""
        switches = getattr(self.brain.privacy, "switches", None)
        if not switches or not switches.tells_use:
            return _CALLS  # there may be a call on in any of them
        try:
            state = switches.read()
        except Exception as e:
            print(f"(clean slate: couldn't tell what uses the microphone: {e.__class__.__name__})")
            return _CALLS
        return {_program(key) for name in ("microphone", "camera") if name in state for a in state[name].apps if a.now and not a.me for key in a.keys} - {""}

    def _plays(self) -> bool:
        try:
            return bool(self.brain.actions.pc.spotify_playing())
        except Exception:
            return False

    # ---------- asking ----------
    def _review(self, slate: Slate) -> str:
        if not slate:
            return self._go(slate)  # what stays only goes out of the way, so there is nothing to ask
        shown = self._show(slate)
        if not shown:  # then only what can be said in a sentence is done
            slate = replace(slate, junk=[], loose=clean_junk.Loose())
            if len(slate.closing) > 6:
                return f"I have no screen to show you the list on, {self.user}, so I've left everything as it is."
        self._slate, parts = slate, []
        if slate.closing:
            parts.append(f"close {_count(len(slate.closing), 'window')}" if len(slate.closing) > 1 and shown else f"close {_and([c.name for c in slate.closing])}")
        if slate.junk:
            parts.append(f"put {_count(len(slate.junk), 'file')}, {_big(sum(j.mark.size for j in slate.junk))}, in the {BIN}")
        if slate.loose.files:
            parts.append(f"sort {_count(len(slate.loose.files), 'file')} on your desktop into folders")
        unsaved = [name for name, why in slate.staying if why == "it isn't saved"]
        lead = f"{_and(unsaved)} {'isn' if len(unsaved) == 1 else 'aren'}'t saved, so {'that stays' if len(unsaved) == 1 else 'those stay'}. " if unsaved else ""
        if not parts:
            return self._go(slate)
        question = f"Shall I {_and(parts)}?"
        hands = self.brain.actions
        hands._ask(question, lambda: self._go(slate), about=_KEY, themselves=True)

        def adjust(text):
            new, answer = change(text, slate), confirm_reply(text, asked=question)
            if self._elsewhere() and (new is not None or answer == "yes"):
                return "Answer me at this computer."
            if isinstance(new, str):
                return f"{new} {question}"
            if new is not None:
                hands._drop_pending()
                return self._review(new) if new else f"Then there's nothing left to do, {self.user}. I've left it all as it is."
            return f"I haven't done anything yet. {question}" if answer == "yes" and not plain_answer(text) else None
        hands.pending.adjust = adjust
        return f"{lead}{'The list is on your display. ' if shown else ''}{question}"

    def _show(self, slate: Slate) -> bool:
        stage = self.brain.stage
        if not stage or stage.presenting:
            return False
        one = lambda text: f"`{label(text)}`"
        lines = ["Say yes for all of it, no, “leave Word open”, “just the windows” or “leave my desktop alone”."]
        if slate.closing:
            lines += ["\n**Closes**", *(f"- {one(c.name)}" for c in slate.closing)]
            if any(c.window.exe in BROWSERS for c in slate.closing):
                lines.append("\nI go through the tabs first and note each address. A window with something typed into a page, or a page I can't read, stays.")
        if slate.junk:
            lines += [f"\n**Goes to the {BIN}**", *(f"- {one(j.path.name)} · {j.why.replace('`', '')}, {_big(j.mark.size)}" for j in slate.junk)]
        if slate.loose.files:
            lines += ["\n**Goes into folders on your desktop**", *(f"- {one(p.name)} · {kind}" for p, _, kind in slate.loose.files)]
        if slate.staying:
            lines += ["\n**Stays open, out of the way**", *(f"- {one(name)} · {why}" for name, why in slate.staying)]
        lines.append("\n“Undo that” brings all of it back afterwards.")
        stage.put_up("Clean slate protocol", "\n".join(lines), kind="tabs", private=True, key=_KEY)
        if not stage.bus.watched():  # his window was closed
            if not self.brain.own_sound:
                return False
            self.brain.own_sound.show()
        return bool(stage.card and stage.card.get("key") == _KEY)

    # ---------- doing it ----------
    def _go(self, slate: Slate) -> str:
        if self.on:
            return f"I'm still at it, {self.user}."
        if why := self._not_now():
            return f"Not {why}, {self.user}. I've left everything as it is."
        self.on, self._asked_in = True, self.brain.deeds.group  # so that "undo that" right after it is about this
        self._stop.clear()
        if not self.apart:
            return self._work(slate)
        self._thread = threading.Thread(target=lambda: self.tell(self._work(slate)), name="clean slate", daemon=True)
        self._thread.start()
        return f"Clean slate protocol, {self.user}."

    def _work(self, slate: Slate) -> str:
        try:
            return self._do(slate)
        except Exception as e:
            print(f"[clean slate] {e.__class__.__name__}: {e}")
            return f"The clean slate protocol broke off, {self.user}. Nothing was deleted for good."
        finally:
            self.on = False

    def _do(self, slate: Slate) -> str:
        if self.brain.stage:
            self.brain.stage.forget_card(_KEY)
        got = SimpleNamespace(asked=[], closed=[], stuck=[], place="", moves=[], put=[], made=[], lost=0)
        trouble, seen = [], None
        try:
            try:
                with self.held._lock:
                    seen = self.held.see()
                    self._close(slate, seen, got)
            except Exception as e:  # Windows' own errors aren't OSErrors
                print(f"(clean slate: the windows: {e.__class__.__name__}: {e})")
                trouble.append("I couldn't get at your windows, so I've left them." if not got.asked else "I lost sight of your windows halfway, so some may still be open.")
            if slate.junk and not self._stop.is_set():
                got.moves, got.lost, left = clean_junk.clear(slate.junk, self._stop.is_set)
                if left:
                    trouble.append(f"I couldn't delete {say_names([p.name for p in left])}.")
            if slate.loose.files and not self._stop.is_set():
                got.put, got.made, left = clean_junk.put_away(slate.loose, self._stop.is_set)
                if left:
                    trouble.append(f"I couldn't move {say_names([p.name for p in left])}.")
        finally:
            did = self._note(got)
        closed, stuck = got.closed, got.stuck
        unsaved = [name for name, why in self._sorted(seen)[1] if why == "it isn't saved"] if seen else []
        if self._stop.is_set():
            return f"Stopped, {self.user}. " + (f"I {_and(did)} before that. Say undo that to have it back." if did else "I hadn't done anything yet.")
        self.fireworks()
        said = [f"Clean slate, {self.user}." + (f" I {_and(did)}." if did else "")]
        if stuck:
            said.append(f"{_and(stuck)} {'is' if len(stuck) == 1 else 'are'} still open and may be asking you something.")
        if unsaved:
            said.append(f"{_and(unsaved)} {'isn' if len(unsaved) == 1 else 'aren'}'t saved, so {'it is' if len(unsaved) == 1 else 'they are'} still open, out of the way.")
        said += trouble
        if did:
            said.append("Say undo that to have it all back.")
        return " ".join(said)

    def _note(self, got) -> list[str]:
        """Write down what was done, for "undo that". What it was, in words."""
        binned = len(got.moves) + got.lost
        if self.brain.files and (binned or got.put):
            self.brain.files.index.refresh()
        did = [x for x in (f"closed {_count(len(got.closed), 'window')}" if got.closed else "", f"put {_count(binned, 'file')} in the {BIN}" if binned else "",
                           f"sorted {_count(len(got.put), 'file')} on your desktop" if got.put else "") if x]
        if did:
            how = {"do": "clean_slate", "place": got.place, "moves": got.moves + got.put, "made": got.made, "lost": got.lost}
            self.brain.deeds.did(f"cleared your desktop ({_and(did)})", how, group=self._asked_in)
        return did

    def _close(self, slate: Slate, seen, got):
        """Close what was agreed to and is still as it was, and put the rest out of the way. got: what came of it, also if this fails halfway."""
        if not slate.closing and not slate.staying:
            return  # "just the junk": the windows are left alone
        now = {c.window.id: c for c in self._sorted(seen)[0]}  # looked at afresh: something may have been written since the question
        entries, desktop = {e["id"]: e for e in seen.entries}, self.held.desktop
        for c in slate.closing:
            w, e = c.window, entries.get(c.window.id)
            if self._stop.is_set():
                break
            if w.id not in now or (now[w.id].window.pid, now[w.id].window.title) != (w.pid, w.title):
                continue
            if w.exe in BROWSERS:  # just before it goes, so that nothing is typed in between
                try:
                    urls = self.tabs.whole(w)
                except Exception as err:
                    print(f"(clean slate: a browser's tabs: {err.__class__.__name__})")
                    urls = []
                if not urls or e["kind"] == "page" and address(e["key"]) != urls[0]:
                    continue  # it shows another page than it did
                e["tabs"] = urls[1:]
            e["closed"] = True
            self.held.keep(seen)  # before it closes. Raises if it can't be written
            got.place = seen.id
            try:
                desktop.close(w.id)
            except Exception as err:
                print(f"(clean slate: a window stayed: {err.__class__.__name__})")
                continue  # it goes out of the way with the others
            got.asked.append(c)
            got.closed.append(c.name)  # until it turns out to be open still
        until = time.monotonic() + CLOSING
        open_ = {w.id for w in desktop.windows()}
        while any(c.window.id in open_ for c in got.asked) and time.monotonic() < until:
            self.wait(0.2)
            open_ = {w.id for w in desktop.windows()}
        waiting = {c.window.id for c in got.asked} & open_
        got.closed, got.stuck = ([c.name for c in got.asked if (c.window.id in waiting) == still] for still in (False, True))
        if not self._stop.is_set():
            if not got.place and seen.entries and not any(e.get("closed") for e in self.held.place.get("windows", ())):
                self.held.keep(seen)  # nothing was closed, but "bring it all back" works. What an earlier one closed is worth more than that
            self.held.ws._minimise([w for w in seen.here if w.id in open_ and w.id not in waiting and not w.minimised])

    def fireworks(self) -> bool:
        """On his display, which comes to the front for them. Whether there is one."""
        stage = self.brain.stage
        if not stage or stage.presenting:
            return False
        try:
            self.monitor_on()
            self.lit = time.time()
            if not stage.bus.watched() and self.brain.own_sound:
                self.brain.own_sound.show()  # his window was closed: it opens, and finds them under way
            else:
                stage.window("front")
            stage.bus.publish("fireworks", at=0)
        except Exception as e:
            print(f"[clean slate] the fireworks: {e.__class__.__name__}: {e}")
        return True

    def shown(self) -> float | None:
        """How many seconds ago the fireworks began, for a page that is only just opening. None once they are over."""
        ago = time.time() - self.lit
        return round(ago, 1) if 0 <= ago < FIREWORKS - 4 else None

    # ---------- and back ----------
    def _windows_back(self) -> str:
        try:
            return self.held.undo(self.held.place["id"])
        except ActionError as e:
            return str(e)
        except (OSError, ImportError, RuntimeError):
            return f"I couldn't reach your windows just now, {self.user}."

    def undo(self, how: dict) -> str:
        from .deeds_kept import _moved

        said, wrong = [], []
        if self.on:
            raise ActionError("I'm still at it. Say stop first.")
        if how["moves"]:
            try:
                said.append(_moved(self.brain, {"moves": how["moves"], "made": how["made"]}) or "Your files are back where they were.")
            except ActionError as e:
                wrong.append(str(e))
        if how.get("lost"):
            said.append(f"{_count(how['lost'], 'file')} {'is' if how['lost'] == 1 else 'are'} in the {BIN}, where you can choose Restore.")
        if how["place"] and self.held.place.get("id") == how["place"]:
            try:
                said.append(self.held.undo(how["place"]))
            except ActionError as e:
                wrong.append(str(e))
        elif how["place"] and self.held.place:
            wrong.append("I only hold the windows of the last clean slate, so the ones from then stay closed.")
        if wrong and not said:
            raise ActionError(" ".join(wrong))
        return " ".join(said + wrong) or "Your windows are back already."


def _count(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def make_clean_slate(cfg, brain, native: bool = True) -> CleanSlate | None:
    """From the config's `clean_slate:` section; on when it's missing. It needs the windows, so not without workspaces."""
    ws = brain.workspaces
    if not (cfg.raw.get("clean_slate") or {}).get("enabled", True) or ws is None or not brain.actions:
        return None
    file = Path(cfg.path(cfg.codex.get("workspace", "./workspace"))) / ".jarvis_clean_slate.json" if native else None
    try:
        if file and time.time() - os.path.getmtime(file) > KEEP_DAYS * 86400:
            file.unlink()
    except OSError:
        pass
    held = HeldPlace(ws, file)
    if ws.held:
        held.open_docs, held.document = ws.held.open_docs, ws.held.document
    tabs = None
    if native:
        from .mac import IS_MAC

        if not IS_MAC:
            from .actions.tab_browser import WindowsTabs

            tabs = WindowsTabs(ws.desktop)
    return CleanSlate(brain, held, tabs, user=cfg.raw.get("user_name", "sir"))
