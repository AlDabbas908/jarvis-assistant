"""Files of any size straight to a friend's Jarvis: "send this clip to Omar", "beam my physics video to Omar". Full quality, as nothing in between has a limit.

The two Jarvises are connected (friends.py). The offer, its names and sizes, goes through their letterbox. The files go over a direct line between the two
computers (friend_line.py), encrypted, and wait for nothing but both being on.

A file from a friend is still a stranger's file:
- Nothing comes without the receiver's own yes, to what it is and how big. "Always allow" doesn't cover it. A no tells the sender nothing.
- It lands in Downloads, in a folder of its own for that friend, never over anything that is there, under a name that can only be a name. It is marked as come from
  the internet, so Windows and macOS look at it before it may start anything. He doesn't open it. "Open it" is the user's to say, and starts no program even then.
- Shortcuts and the files that steer a folder aren't taken at all, as those do things when merely looked at.
- What they called it is only ever shown and said as theirs, never given to a model, and isn't kept in the log.
- Exactly the bytes that were offered are taken, no more, and only what arrives whole, by its fingerprint, gets its name.

When the line breaks or a computer sleeps, the receiver has the other come back on it and it goes on where it was, for up to KEEP. While someone plays on either of
the two, it goes at a pace the game doesn't feel.

Kept in workspace/.jarvis_friend_beams.json: what is offered, on its way or lately came. What has come so far is a .part file where it will land.
"""
from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from .actions.pc import ActionError
from .actions.runner import plain
from .alerts import _and
from .clips import _GROUP, LATELY
from .conversation import unkept
from .downloads_fs import downloads
from .files import TYPES, File
from .friend_line import CHUNK, LineLost, possible
from .friend_talk import _LAST, _NOT_WHO, clean_words, people
from .friends import NotSent
from .mac import IS_MAC
from .other_computer import _free, safe_name

KIND = "beam"
MOST_FILES = 20
MOST_SIZE = 1 << 46          # of one file: 70 TB, only so that a number is a number
MOST_WAITING = 3             # offers from one friend that the user hasn't settled
MOST_TOLD = 8                # brought up in a day, from one friend
KEEP = timedelta(days=3)     # and longer for what takes longer at SLOWEST
SLOWEST = 30_000             # bytes a second. A line that does less for a while isn't kept
PACED = 600                  # that while, in seconds
RECENT = timedelta(days=1)   # "open what Omar sent me"
AGAIN = timedelta(hours=3)
ROOM = 1_000_000_000         # left free on the disk
WAITS = (0, 10, 60, 300, 900, 3600)  # seconds before the line is tried again, longer each time it comes to nothing
HASHING = 1800               # to go over what is there already, of a very big file
SMALL = 1 << 16              # a piece, while a game is on

PROGRAMS = frozenset("exe msi msix msixbundle appx appinstaller bat cmd com ps1 psm1 vbs vbe js jse wsf wsh hta scr cpl dll sys msc jar reg inf gadget chm iso img vhd vhdx app dmg pkg mpkg "
                     "command tool workflow action scpt applescript sh py pyw rb pl apk ipa deb rpm xll xlam xlsb docm xlsm pptm ppam dotm xltm one mobileconfig prefpane".split())
TAKEN_FOR = frozenset("lnk url scf pif library-ms search-ms searchconnector-ms settingcontent-ms appref-ms website theme themepack deskthemepack desktop webloc inetloc fileloc".split())
STEERS = frozenset(("desktop.ini", "autorun.inf", "thumbs.db", "folder.htt", "ds_store"))
CALLED = (("video", "a video"), ("picture", "a picture"), ("audio", "a sound file"), ("pdf", "a PDF"), ("word", "a document"), ("sheet", "a spreadsheet"), ("slides", "a presentation"), ("zip", "a zip file"), ("text", "a text file"))

# ---------- understanding ----------
_J = r"(?:'s|s'|')? (?:jarvis|computer|pc|mac)"
_WHO = r"(?P<who>[\w][\w .,'&-]{0,70}?)"
_WAY = r"(?: (?:straight|directly|right))?(?: over| across)?"
_CLIP = r"(?:(?:the|that|this|my)(?: last| latest)? (?:game )?(?:clip|replay))"
_THESE = r"(?:(?:this|these|the selected|the) files?(?: (?:i(?:'ve| have)? )?(?:selected|highlighted|have open))?|what i(?:'ve| have) selected)"
_POLITE = r"(?:(?:please|can you|could you|will you|and|then|now|go ahead and) )*"
_BEAM = [re.compile(p, re.I) for p in (rf"{_POLITE}beam (?:over )?(?P<what>.+?){_WAY} to {_WHO}(?:{_J})?", rf"{_POLITE}beam {_WHO} (?P<what>(?:my|the|this|that|these) .+)")]
_THEIRS = [re.compile(p, re.I) for p in (rf"{_POLITE}(?:send|share|transfer|pass|copy|get) (?P<what>.+?){_WAY} (?:to|with) {_WHO}{_J}", rf"{_POLITE}send {_WHO}{_J} (?P<what>(?:my|the|this|that|these) .+)")]
_SEND = [re.compile(p, re.I) for p in (rf"{_POLITE}(?:send|share|forward|transfer|pass) (?P<what>{_CLIP}|{_THESE}){_WAY} (?:to|with) {_WHO}", rf"{_POLITE}send {_WHO} (?P<what>{_CLIP}|{_THESE})")]
_OTHER_WAY = re.compile(r"\b(?:on|over|via|through|using|by|in)(?: an?)? (?:what'?s ?app|whats ?up|discord|this ?cord|e-?mail|outlook|gmail|teams|air ?drop|bluetooth|google drive|one ?drive)$", re.I)
_NOT_A_FILE = re.compile(r"\b(?:tricks?|routines?|pipelines?|invit(?:e|ation)s?|messages?|texts?|e-?mails?|questions?|answer|reply|love|regards|hi|hello|how to|link|page|site|location|address|playlist|song|screen|control|memory|calendar|free time)\b", re.I)
_ONES = r"(?:it|that|this|(?:(?:the|my|that|this|his|her|their) )?(?:\w+ )?(?:files?|clips?|videos?|beam(?:ing)?|transfers?))"
_OURS = re.compile(r"\b(?:beam(?:ing)?|transfers?)\b", re.I)  # words that are about this and nothing else he does
_FILE = re.compile(r"\b(?:files?|clips?|replays?|videos?|movies?|films?|recordings?|pdfs?|documents?|docs?|essays?|slides|presentations?|powerpoints?|photos?|pictures?|images?|screenshots?|spreadsheets?|zips?|notes|ia|internal assessment|homework|worksheets?|lab reports?|reports?|drafts?|project)\b|\w\.[a-z0-9]{2,4}$", re.I)
_HOW = [re.compile(p, re.I) for p in (
    rf"(?:how(?:'s| is| are)|how far is) (?P<it>{_ONES})(?: (?:going |coming )?(?:to|for|from) {_WHO})?(?: (?:going|doing|coming(?: along)?|getting on|along))?",
    rf"(?:has|did|have) {_WHO} (?:got(?:ten)?|get|receive[d]?|take[n]?|took) (?P<it>{_ONES})(?: yet)?",
    rf"(?:is|has|are|have) (?P<it>{_ONES})(?: (?:to|for|from) {_WHO})? (?:there|here|done|sent|arrived?|finished|gone(?: through)?|come|through)(?: yet)?",
    r"how (?:long|much) is left|how much longer", rf"how (?:much (?:longer|more)|long)(?: (?:is left )?(?:for|on|until|till|of|will) (?P<it>{_ONES})(?: takes?| to {_WHO})?(?: is there| is left)?)?")]
_STOP = re.compile(rf"(?:stop|cancel|abort|call off|quit) (?P<it>(?:sending|beaming|getting|taking)(?: {_ONES})?|{_ONES})(?: (?:to|from) {_WHO})?", re.I)
_SENT = rf"(?:what|whatever|(?:the|that|those) (?P<it>files?|clips?|videos?|things?))(?: that)? {_WHO}(?:{_J})? (?:sent|beamed|offered|wants? to send)(?: (?:me|over|to me))*"
_TAKE = re.compile(rf"(?:take|accept|get|download|let in) {_SENT}", re.I)
_OPEN = re.compile(rf"(?:open|show me|show|play|watch|where(?:'s| is)) {_SENT}", re.I)


class Asked:
    """kind: send, how, stop, take or open. sure: 2 if said in words that can only mean this, 1 if it is for a friend's Jarvis, 0 if it could go some other way."""

    def __init__(self, kind: str, who=(), what: str = "", sure: int = 2):
        self.kind, self.who, self.what, self.sure = kind, list(who), what, sure

    def __repr__(self):
        return f"{self.kind} {' + '.join(self.who)} {self.what!r}{'' if self.sure else ' ?'}"


def understand(text: str) -> Asked | None:
    """What `text` wants of files going to or from friends, or None. The last three kinds only count while there is something they could mean."""
    text = text.replace("’", "'")
    said = " ".join(plain(text).split())
    if (m := _LAST.search(text)) and not re.search(r"\bjarvis$", said, re.I):  # "send it to Omar's Jarvis": here his name isn't who is spoken to
        said = f"{said} {m[1]}"
    if not said or len(said.split()) > 30:
        return None

    def who(name) -> list[str]:
        if not name or re.match(r"(?:the|your|this|that|our|(?:my )?other)\b", name, re.I):
            return []
        them = people(name)
        return [] if not them or not all(them) or any(_NOT_WHO.fullmatch(n) or _GROUP.fullmatch(n) for n in them) else them
    if not _OTHER_WAY.search(said):
        for forms, sure in ((_BEAM, 2), (_THEIRS, 1), (_SEND, 0)):
            for rx in forms:
                m = rx.fullmatch(said)
                if m and not who(m["who"]):
                    return None  # "beam it to my Mac"
                if m and not _NOT_A_FILE.search(m["what"]):
                    return Asked("send", who(m["who"]), m["what"], sure)
    for kind, forms in (("how", _HOW), ("stop", [_STOP]), ("take", [_TAKE]), ("open", [_OPEN])):
        for rx in forms:
            if m := rx.fullmatch(said):
                d = m.groupdict()
                name = d.get("who")
                them = who(name)
                if not name or them:
                    return Asked(kind, them, d.get("it") or "")
    return None


# ---------- files ----------
def kind_of(name: str) -> str:
    ext = name.rpartition(".")[2].lower() if "." in name else ""
    if ext in PROGRAMS:
        return "a program, or something that can run one"
    return next((said for kind, said in CALLED if ext in TYPES[kind]), "a file")


def not_taken(name: str) -> bool:
    """Whether it does something just by lying in a folder, or leads elsewhere."""
    return name.lower().lstrip(".") in STEERS or name.rpartition(".")[2].lower() in TAKEN_FOR


def said_size(n: float) -> str:
    for unit, of in (("terabytes", 1e12), ("gigabytes", 1e9), ("megabytes", 1e6)):
        if n >= of:
            x = n / of
            return f"{x:.1f} {unit}" if x < 10 and round(x, 1) != round(x) else f"1 {unit[:-1]}" if round(x) == 1 else f"{x:.0f} {unit}"
    return "less than a megabyte"


def said_time(seconds: float) -> str:
    m = round(seconds / 60)
    return "less than a minute" if m < 1 else f"about {m} minute{'s' if m > 1 else ''}" if m < 90 else f"about {round(seconds / 3600)} hours"


def from_the_internet(path: Path):
    """The mark a browser puts on a download, before it has its real name."""
    try:
        if sys.platform == "win32":
            with open(f"{path}:Zone.Identifier", "w", encoding="ascii") as f:
                f.write("[ZoneTransfer]\r\nZoneId=3\r\n")
        elif IS_MAC:
            subprocess.run(["/usr/bin/xattr", "-w", "com.apple.quarantine", f"0081;{int(time.time()):x};Jarvis;", str(path)], capture_output=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError) as e:  # a disk that has no room for such marks, as a USB stick
        print(f"[beam] not marked as downloaded: {e.__class__.__name__}")


@contextlib.contextmanager
def _awake():
    """The computer doesn't go to sleep by itself meanwhile. Its screen may."""
    held = None
    if sys.platform == "win32":
        import ctypes

        tell = ctypes.windll.kernel32.SetThreadExecutionState
        tell.argtypes, tell.restype = [ctypes.c_uint], ctypes.c_uint
        tell(0x80000001)  # for as long as this thread is there and doesn't take it back
        held = lambda: tell(0x80000000)  # noqa: E731
    elif IS_MAC:
        with contextlib.suppress(OSError):
            held = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).terminate
    try:
        yield
    finally:
        if held:
            held()


def read_offer(body: dict) -> list[dict] | None:
    """[{name, size}] of what another Jarvis offers, or None if it isn't an offer. Names as they may be kept here."""
    given = body.get("files")
    if not isinstance(given, list) or not 0 < len(given) <= MOST_FILES:
        return None
    out = []
    for f in given:
        if not isinstance(f, dict) or not isinstance(f.get("name"), str) or type(f.get("size")) is not int or not 0 <= f["size"] <= MOST_SIZE:
            return None
        out.append({"name": safe_name(clean_words(f["name"], 250)), "size": f["size"]})
    return out


class Over(Exception):
    """One side has called it off, or it can't go on. .say: for the user, or "" when they know."""

    def __init__(self, say: str = "", waits: bool = False):
        super().__init__(say)
        self.say, self.waits = say, waits  # waits: the user can put it right and have it go on


class FriendBeam:
    def __init__(self, talk, lines, path: Path | None = None, clips=lambda: None, files=lambda: None, these=lambda: [], playing=lambda: None, pace: float = 0.5, downloads: Path | None = None,
                 finished=lambda what, files: None, draft=lambda said: None, clock=time.monotonic, sleep=time.sleep):
        """talk: the FriendTalk. lines: friend_line.Lines. clips(), files(): the Clips and the Files, or None. these(): paths of what is selected or in front.
        playing(): the game that is on. pace: megabytes a second meanwhile. finished: writes down what came, so that it can be undone.
        draft(said): the path of one of the user's own drafts, such as "my physics IA", or None."""
        self.talk, self.lines, self.path, self.clips, self.files, self.these, self.playing, self.pace = talk, lines, path, clips, files, these, playing, pace
        self.downloads, self.finished, self.draft, self.clock, self.sleep = downloads, finished, draft, clock, sleep
        # {id, mine (the user sends), who, files: [{name, size, and of ours: path, time}], state, at, told, last, tried, next, room}
        # state, sending: offered, going. Receiving: came (not settled), taking, here (done, .paths).
        self.beams: list[dict] = []
        self.known: list[str] = []            # friends of whom the user knows that the two computers see each other's address
        self._told: dict[str, list] = {}
        self._done: dict[str, tuple] = {}     # id -> (bytes so far, bytes when the line opened, when it opened, whether direct)
        self._busy: dict[str, threading.Lock] = {}
        self._ringing: set[str] = set()
        self._paces: dict[str, tuple] = {}    # id -> since when, and how much since
        self._lock, self._stop = threading.RLock(), threading.Event()
        self._load()
        talk.friends.on(KIND, self._came)
        talk.more.append(self.due)
        talk.forgotten.append(self.forget)

    # ---------- what is kept ----------
    @staticmethod
    def _saved_beam(b) -> bool:
        try:
            # Only an outgoing offer that the user approved can resume as a sender.
            if type(b["mine"]) is not bool or b["state"] not in (("offered", "going") if b["mine"] else ("came", "taking", "here")):
                return False
            if not re.fullmatch(r"[0-9a-f]{16}", b["id"]) or not isinstance(b["who"], str) or not read_offer(b):
                return False
            if datetime.fromisoformat(b["at"]).tzinfo or type(b["told"]) is not int:
                return False
            if b["mine"]:
                return isinstance(b.get("called"), str) and all(isinstance(f.get("path"), str) and type(f.get("time")) is int for f in b["files"])
            if b["state"] == "here":
                return (isinstance(b["into"], str) and isinstance(b["paths"], list) and len(b["paths"]) == len(b["files"])
                        and all(isinstance(p, str) and p for p in b["paths"]))
            if b["state"] == "came" and b["told"]:
                return datetime.fromisoformat(b["last"]).tzinfo is None
            return True
        except (ValueError, TypeError, KeyError, AttributeError):
            return False

    def _load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path and self.path.exists() else {}
            self.beams = [b for b in d.get("beams", []) if self._saved_beam(b)]
            self.known = list(d.get("known", []))
            self._told = {k: [datetime.fromisoformat(t) for t in v] for k, v in d.get("said", {}).items()}
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as e:
            print(f"(friends' files: starting afresh, it couldn't be read: {e.__class__.__name__})")
        for b in self.beams:
            b.update(tried=0, next=0.0)
            if b["state"] in ("offered", "going", "taking"):
                self._agree(b)

    def _save(self):
        """Raises OSError if it can't."""
        if not self.path:
            return
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = self.path.with_suffix(".new")
            new.write_text(json.dumps({"beams": self.beams, "known": self.known, "said": {k: [t.isoformat() for t in v] for k, v in self._told.items() if v}}, ensure_ascii=False), encoding="utf-8")
            new.replace(self.path)

    def _keep(self):
        try:
            self._save()
        except (OSError, ValueError) as e:
            print(f"(friends' files: couldn't write it down: {e.__class__.__name__})")

    def _on(self, b: dict) -> bool:
        return any(x is b for x in self.beams)

    def _drop(self, b: dict, clean: bool = True):
        """It is over. clean: what came of it so far goes too."""
        with self._lock:
            self.beams = [x for x in self.beams if x is not b]
            self._keep()
        self.lines.over(KIND, b["id"])
        self._done.pop(b["id"], None)
        whole = [Path(f["path"]) for f in b["files"] if f.get("path")] if not b["mine"] and b["state"] != "here" else []
        if whole and self.talk.friends.get(b["who"]):
            self.finished(f"took {len(whole)} of the files {self._name(b)} was sending", whole)
        if clean and not b["mine"] and b["state"] != "here":
            busy = self._busy.setdefault(b["id"], threading.Lock())
            if busy.acquire(blocking=False):
                self._clean(b, busy)
            else:  # once nobody writes there any more
                threading.Thread(target=lambda: busy.acquire() and self._clean(b, busy), name="friends' files, clearing up", daemon=True).start()

    def _clean(self, b: dict, busy):
        try:
            for i in range(len(b["files"])):
                with contextlib.suppress(OSError):
                    self._part(b, i).unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                self._into(b).rmdir()  # only if it is empty
        finally:
            busy.release()

    def forget(self, id: str = ""):
        """That friend is gone, or everyone."""
        with self._lock:
            gone = [b for b in self.beams if not id or b["who"] == id]
            self._told = {k: v for k, v in self._told.items() if id and k != id}
            self.known = [k for k in self.known if id and k != id]
        for b in gone:
            self._drop(b)
        self.lines.forget(id)

    # ---------- words ----------
    @property
    def user(self) -> str:
        return self.talk.user

    def _name(self, b: dict) -> str:
        return (self.talk.friends.get(b["who"]) or {"name": "Someone"})["name"]

    def _what(self, b: dict) -> str:
        """What the user calls it: "your Rocket League clip", "a video"."""
        if b["mine"]:
            return b["called"]
        fs = b["files"]
        return kind_of(fs[0]["name"]) if len(fs) == 1 else f"{len(fs)} files"

    @staticmethod
    def _size(b: dict) -> int:
        return sum(f["size"] for f in b["files"])

    def _addresses(self, ids) -> str:
        """Said before the first yes with each friend."""
        return "" if all(i in self.known for i in ids) else "The two computers connect directly for that, so each learns the other's internet address. "

    # ---------- what the user says ----------
    def handle(self, text: str) -> str | None:
        """What to say to it, or None if it isn't about a file to or from a friend's Jarvis."""
        w = understand(text)
        if w is None:
            return None
        them = [self.talk.friends.find(n) for n in w.who]
        try:
            if w.kind == "send":
                if not w.sure and not (all(f and f["sure"] for f in them) and possible()):
                    return None  # then it goes the way it always did, as on WhatsApp
                return self._send(w, them, text)
            if any(f is None for f in them):
                return None
            return self._about(w, them)
        except (ActionError, NotSent) as e:
            return str(e) if isinstance(e, ActionError) else f"{str(e).rstrip('.')}, {self.user}."

    def _send(self, w: Asked, them: list, text: str) -> str | None:
        last = getattr(self.clips(), "last", None)
        clip = re.fullmatch(_CLIP, w.what, re.I) or last and last.game and re.search(r"\b(?:clip|replay)\b", w.what, re.I) and last.game.lower() in w.what.lower()
        it = re.fullmatch(r"(?:it|that|this|these|them)", w.what, re.I)
        a_file = it or clip or re.fullmatch(_THESE, w.what, re.I) or _FILE.search(w.what)
        if not a_file and (w.sure == 1 or None in them):
            return None  # "send my number to Omar's Jarvis", "beam the lights to red"
        if missing := next((n for n, f in zip(w.who, them) if f is None), None):
            self.talk.runner.moved_on()
            return f"I'm not connected with {missing}'s Jarvis, {self.user}. Say, connect me with {missing}'s Jarvis, and I'll make an invitation. Then I can send files straight there."
        if not possible():
            self.talk.runner.moved_on()
            return f"This computer can't open a direct line to another, {self.user}. That needs a Windows PC, or a Mac with Apple's own chip."
        if clip or it and self._fresh_clip():
            if last and last.path.is_file():
                self.talk.runner.moved_on()
                return self._offer(them, [last.path], last.called, text)
            if clip:
                return f"I haven't made a clip since I started, {self.user}. Say “clip that” during a game." if w.sure else None
        files = self.files()
        if it or re.fullmatch(_THESE, w.what, re.I):
            just = files.just_found() if files else None  # "beam it to Omar", once he has found it
            paths = [just.path] if just and re.fullmatch("it|that", w.what, re.I) else self.these() or ([just.path] if just else [])
            if not paths:
                return f"I don't see which file you mean, {self.user}. Select it in its folder, or tell me its name." if w.sure == 2 or w.sure and not it else None
            self.talk.runner.moved_on()
            return self._offer(them, paths, "", text)
        self.talk.runner.moved_on()
        if draft := self.draft(w.what):
            return self._offer(them, [draft], "", text)
        said = files.to_send(re.sub(r"^(?:my|the) ", "", w.what, flags=re.I), lambda f: self._found(them, f.path, text)) if files else None
        return said or f"I couldn't find {w.what} in your folders, {self.user}, so nothing was sent."

    def _fresh_clip(self) -> bool:
        clips = self.clips()
        return bool(clips and clips.last and clips.clock() - clips.last.at < LATELY)

    def _found(self, them: list, path: str, text: str) -> str:
        """The file was found, perhaps only once the user had said which of them."""
        try:
            return self._offer(them, [path], "", text)
        except ActionError as e:
            return str(e)

    def _offer(self, them: list[dict], paths: list, called: str, text: str) -> str:
        paths, files = [Path(p) for p in paths], []
        if len(paths) > MOST_FILES:
            raise ActionError(f"That's {len(paths)} files, {self.user}. I send up to {MOST_FILES} at a time. Put them in a zip and I'll send that.")
        for p in paths:
            if p.is_dir():
                raise ActionError(f"I can only send files, {self.user}, not a whole folder. Zip it and I'll send that.")
            try:
                with open(p, "rb") as f:  # and not only its name: it may be in the cloud, or not ours to read
                    at = os.fstat(f.fileno())
            except OSError as e:
                raise ActionError(f"I couldn't read {p.name}, {self.user}. Is it still there, and on this computer rather than only in the cloud?") from e
            if not_taken(p.name):
                raise ActionError(f"{p.name} is only a shortcut or a setting of its folder, {self.user}, so it's no use to anyone else. Send the file itself.")
            files.append({"name": p.name, "size": at.st_size, "path": str(p.resolve()), "time": at.st_mtime_ns})
        called = called or (paths[0].name if len(paths) == 1 else f"{len(paths)} files")
        whose = self.talk._whose(them)
        size = said_size(sum(f["size"] for f in files))

        def go() -> str:
            return self._go(them, files, called)
        lead = f"{called[0].upper()}{called[1:]}, {size}, would go straight to {whose}, at full quality. {self._addresses([f['id'] for f in them])}"
        waiting = [f["name"] for f in them if not f["sure"]]
        lead += f"{_and(waiting)} {'has' if len(waiting) == 1 else 'have'}n't used your invitation yet, so it waits until then. " if waiting else ""
        question = self.talk._question(f"{lead}Shall I send it?", go, f"Sending {called} to {whose}. Nothing has gone yet.", to=whose, words=called, files=tuple(map(str, paths)), asked=text)
        newer = next((c for c in self.talk.runner.pending.concerns if c.newer), None)
        if newer:
            self.talk.runner.pending.swap = lambda run: self._offer(them, [newer.newer if os.path.samefile(p, newer.old) else p for p in paths], "", "")
        return question

    def _go(self, them: list[dict], files: list[dict], called: str) -> str:
        """After the yes."""
        for f in files:
            if not self._same(f):
                raise ActionError(f"{f['name']} has changed since I asked, {self.user}, so I've sent nothing. Tell me again and I'll take it as it is now.")
        failed = []
        for friend in them:
            b = {"id": secrets.token_hex(8), "mine": True, "who": friend["id"], "files": [dict(f) for f in files], "state": "offered", "at": self.talk.now().isoformat(timespec="seconds"), "told": 0, "last": "", "called": called,
                 "tried": 0, "next": 0.0}
            try:
                self._agree(b)  # before it goes, so that no answer can come too early
                with self._lock:
                    self.beams.append(b)
                    self._know(friend["id"])
                    self._save()
                b["msg"] = self.talk.friends.send(friend, KIND, {"do": "offer", "id": b["id"], "files": [{"name": f["name"], "size": f["size"]} for f in files]})
            except (NotSent, OSError) as e:
                self._drop(b)
                failed.append((friend["name"], str(e) if isinstance(e, NotSent) else "I couldn't write it down."))
        if len(failed) == len(them):
            raise ActionError(f"{failed[0][1].rstrip('.')}, {self.user}, so nothing was sent.")
        went = [f["name"] for f in them if f["name"] not in [n for n, _ in failed]]
        self.talk._did(f"offered {_and(went)} {called}")
        return f"Offered, {self.user}. It goes once {_and(went)} {'says' if len(went) == 1 else 'say'} yes, while both computers are on. I'll tell you when it's there." + (f" It couldn't go to {_and([n for n, _ in failed])}." if failed else "")

    def _know(self, id: str):
        self.known = [k for k in self.known if k != id][-49:] + [id]

    def _about(self, w: Asked, them: list[dict]) -> str | None:
        ids = [f["id"] for f in them]
        mine = [b for b in self.beams if not ids or b["who"] in ids]
        if w.kind in ("take", "open"):
            state = "came" if w.kind == "take" else "here"
            b = next((b for b in reversed(mine) if b["state"] == state), None)
            if b is None:
                return None
            if re.match("clip|video", w.what, re.I) and self._what(b) != "a video":
                return None
            self.talk.runner.moved_on()
            return self._bring(b) if w.kind == "take" else self._show(b)
        going = [b for b in mine if b["state"] in ("offered", "going", "taking")]
        if not going:
            return None
        if self.talk.runner.awaiting() and (w.kind == "stop" or self.talk.runner.pending is not self.talk._asked_here):
            return None  # it is about what was asked
        ours = w.who or _OURS.search(w.what)
        if w.kind == "stop" and not ours:
            return None  # "stop the video" could be any
        if w.kind == "how" and not ours and not any(self.lines.on(KIND, b["id"]) for b in going):
            return None  # "how's it going?" is small talk, unless something is on its way right now
        if w.kind == "stop":
            self.talk.runner.moved_on()
        if w.kind == "how":
            return " ".join(self._stands(b) for b in going[-3:])
        if len(going) > 1 and not w.who:
            return f"Which one, {self.user}? {_and([self._line(b) for b in going])} are on their way."
        whole = any(f.get("path") for b in going if not b["mine"] for f in b["files"])
        for b in going:
            self._call_off(b)
        return f"Stopped, {self.user}. {'Nothing more goes' if going[-1]['mine'] else 'Nothing more comes'}, and " + ("the files that were here whole stay in Downloads." if whole else "what had arrived of it is thrown away.")

    def _line(self, b: dict) -> str:
        return f"{self._what(b)} {'to' if b['mine'] else 'from'} {self._name(b)}"

    def _stands(self, b: dict) -> str:
        name, what = self._name(b), self._what(b)
        if b["state"] == "offered":
            return f"{name} hasn't said yes to {what} yet, {self.user}." if not self.talk.friends.on_its_way(b.get("msg", "")) else f"{name}'s Jarvis hasn't heard of it yet, {self.user}. Their computer is probably off."
        at = self._done.get(b["id"])
        if not at or not self.lines.on(KIND, b["id"]):
            return f"I'm waiting for {name}'s computer, {self.user}. It goes on where it was once both are on."
        so_far, first, since, direct = at
        whole, speed = max(1, self._size(b)), (so_far - first) / max(0.5, self.clock() - since)
        left = f", {said_time((whole - so_far) / speed)} to go" if speed > 1000 else ""
        slow = "" if direct else " It can't go straight there, so it takes a slower way round."
        slow = " I'm holding it back while you play." if self.playing() else slow
        return f"{what[0].upper()}{what[1:]} {'to' if b['mine'] else 'from'} {name} is {min(99, int(100 * so_far / whole))} percent there{left}, {self.user}.{slow}"

    def _call_off(self, b: dict):
        with contextlib.suppress(NotSent):
            self.talk.friends.send(b["who"], KIND, {"do": "stop", "id": b["id"]})
        self._drop(b)

    def _show(self, b: dict) -> str:
        """Opens it, or shows it in its folder. Never a program."""
        there = [p for p in b["paths"] if os.path.isfile(p)]
        files = self.files()
        if not there or not files:
            return f"It isn't there any more, {self.user}." if not there else f"It's in Downloads, in {Path(there[0]).parent.name}, {self.user}."
        if len(there) > 1 or kind_of(there[0]).startswith("a program") or Path(there[0]).suffix.lower().lstrip(".") not in TYPES["video"] | TYPES["picture"] | TYPES["audio"] | TYPES["document"] | TYPES["sheet"] | TYPES["slides"]:
            files.reveal(there[0])
            return f"Here's where it is, {self.user}." + (" It could run something, so I leave opening it to you." if kind_of(there[0]).startswith("a program") else "")
        files.opener(there[0])
        return f"Here it is, {self.user}."

    # ---------- what is offered ----------
    def _came(self, friend: dict, body: dict):
        """From the letterbox: only put down. Raises OSError if that fails, and it comes again."""
        id, do = body.get("id"), body.get("do")
        if not isinstance(id, str) or not re.fullmatch(r"[0-9a-f]{16}", id):
            return
        b = next((b for b in self.beams if b["id"] == id), None)
        if b and b["who"] != friend["id"]:
            return
        if do == "stop" and b and b["state"] != "here":
            told = b["state"] not in ("came",) or b["told"]
            self._drop(b)
            if told:
                self.talk._note(f"{friend['name']} has called off {self._what(b)}, {self.user}." if not b["mine"] else f"{friend['name']} has stopped taking {self._what(b)}, {self.user}.")
        elif do == "got" and b and b["state"] == "going":
            self._there(b)
        elif do == "offer" and not b:
            files, now = read_offer(body), self.talk.now()
            if not files:
                return
            with self._lock:
                waiting = [x for x in self.beams if x["who"] == friend["id"] and x["state"] == "came"]
                if len(waiting) >= MOST_WAITING:
                    return
                b = {"id": id, "mine": False, "who": friend["id"], "files": files, "state": "came", "at": now.isoformat(timespec="seconds"), "told": 0, "last": "", "tried": 0, "next": 0.0}
                self.beams.append(b)
                try:
                    self._save()
                except OSError:
                    self.beams.remove(b)
                    raise

    @staticmethod
    def _called(name: str) -> str:
        """Their name for it, as theirs. With its ending where he doesn't say what it is, as "holiday.mp4.exe" isn't a holiday."""
        return unkept(clean_words(name if kind_of(name).startswith("a program") or kind_of(name) == "a file" else name.rpartition(".")[0], 60))

    def _asks(self, b: dict) -> str:
        name, fs = self._name(b), b["files"]
        kinds = [kind_of(f["name"]) for f in fs]
        what = f"{kinds[0]}, called {self._called(fs[0]['name'])}" if len(fs) == 1 else f"{len(fs)} files"
        said = f"{name} wants to send you {what}, {said_size(self._size(b))}. "
        if any(not_taken(f["name"]) for f in fs):
            return said + f"But {'it is' if len(fs) == 1 else 'one of them is'} a kind of file that can do something without being opened, {self.user}, so I won't take it."
        if not possible():
            return said + f"But this computer can't open a direct line to another, {self.user}. That needs a Windows PC, or a Mac with Apple's own chip."
        if any(k.startswith("a program") for k in kinds):
            said += ("" if len(fs) == 1 else "One of them is a program, or can run one. ") + "It could do anything to this computer once you open it, so only take it if you expected it. "
        return said + self._addresses([b["who"]]) + "It goes into Downloads, and I won't open it. Shall I take it?"

    def _bring(self, b: dict) -> str:
        text = self._asks(b)
        if text.endswith("?"):
            self._ask(b, text)
        else:
            self._drop(b)
        return text

    def _ask(self, b: dict, text: str):
        def no() -> str:
            self._drop(b)
            return f"Then I've left it, {self.user}, and told {self._name(b)} nothing."
        self.talk._question(text, lambda: self._take(b), f"{self._name(b)} offers the user a file through their Jarvis. Taking it.", refused=no)

    def _take(self, b: dict) -> str:
        """After the yes."""
        if not self._on(b) or b["state"] != "came":
            raise ActionError(f"That offer is gone, {self.user}, so I've taken nothing.")
        if not possible():
            raise ActionError(f"This computer can't open a direct line to another, {self.user}. That needs a Windows PC, or a Mac with Apple's own chip.")
        short = self._short(b)
        if short:
            raise ActionError(f"There isn't enough room for it, {self.user}. It needs {said_size(short)} more. Make some, and say, take what {self._name(b)} sent.")
        self._agree(b)
        with self._lock:
            b.update(state="taking", at=self.talk.now().isoformat(timespec="seconds"), tried=0, next=0.0)
            self._know(b["who"])
            self._keep()
        self._ring(b)
        return f"Taking it, {self.user}. I'll tell you when all of it is here."

    # ---------- the line ----------
    def _agree(self, b: dict):
        self.lines.agree(b["who"], KIND, b["id"], lambda line: self._over_the_line(b, line))

    def _ring(self, b: dict):
        """Have the other side come on the line, without waiting here."""
        with self._lock:
            if b["id"] in self._ringing:
                return
            self._ringing.add(b["id"])

        def run():
            try:
                before = self._done.get(b["id"], (0,))[0]
                if not self.lines.ring(b["who"], KIND, b["id"]):
                    b["tried"] += 1
                else:
                    while self.lines.on(KIND, b["id"]) and not self._stop.wait(0.2):
                        pass
                    b["tried"] = 1 if self._done.get(b["id"], (0,))[0] > before + 20 * CHUNK else b["tried"] + 1
            except NotSent as e:
                print(f"[beam] {e}")
                b["tried"] += 1
            finally:
                b["next"] = self.clock() + WAITS[min(b["tried"], len(WAITS) - 1)]
                with self._lock:
                    self._ringing.discard(b["id"])
        threading.Thread(target=run, name="friends' files", daemon=True).start()

    def tend(self):
        """Take up again what was broken off, and let go of what is too old."""
        now = self.talk.now()
        for b in list(self.beams):
            age = now - datetime.fromisoformat(b["at"])
            if b["state"] == "taking" and all(f.get("path") for f in b["files"]):
                self._landed(b)  # the line went, or he was closed, just before that
            elif age > (RECENT if b["state"] == "here" else KEEP + timedelta(seconds=self._size(b) / SLOWEST)):
                self._drop(b)
                if b["mine"]:
                    self.talk._note(f"{self._name(b)} never took {b['called']}, {self.user}, so I've let it go." if b["state"] == "offered" else f"{self._name(b)}'s computer hasn't been there for the rest of {b['called']}, {self.user}, so I've let it go.")
                elif b["state"] == "taking":
                    self.talk._note(f"The rest of what {self._name(b)} was sending never came, {self.user}, so I've let it go.")
            elif (b["state"] == "taking" or b["state"] == "going" and not b["tried"]) and not self.lines.on(KIND, b["id"]) and self.clock() >= b["next"]:
                self._ring(b)  # the receiver keeps at it. The sender only tries once, when he has just started again

    def _over_the_line(self, b: dict, line):
        """One go of it, on the line's own thread."""
        with self._busy.setdefault(b["id"], threading.Lock()):  # an older line about it may still be letting go
            if not self._on(b) or b["state"] not in ("offered", "going", "taking"):
                return
            try:
                with _awake():
                    self._give(b, line) if b["mine"] else self._get(b, line)
            except Over as e:
                self._ended(b, e)
                return
            except OSError as e:
                self._ended(b, self._trouble(b, e))
                return
            finally:
                if not b["mine"] and all(f.get("path") for f in b["files"]):  # also when the line goes just then
                    self._landed(b)
                self._paces.pop(b["id"], None)

    def _trouble(self, b: dict, e: OSError) -> Over:
        print(f"[beam] {e.__class__.__name__} {e.errno}")
        if e.errno == errno.ENOSPC or getattr(e, "winerror", 0) in (39, 112):
            return self._no_room(b)
        return Over(f"I couldn't write down what {self._name(b)} is sending, {self.user}. Say, take what {self._name(b)} sent, to try again.", waits=True)

    def _no_room(self, b: dict) -> Over:
        return Over(f"The disk is full, {self.user}, so the rest of what {self._name(b)} is sending has to wait. Make some room, and say, take what {self._name(b)} sent.", waits=True)

    def _ended(self, b: dict, e: Over):
        if not self._on(b):
            return
        if e.waits:
            with self._lock:
                b.update(state="came", told=2)
                self._keep()
            self.lines.over(KIND, b["id"])
        else:
            self._drop(b)
        if e.say:
            self.talk._note(e.say)

    def _hold_back(self, b: dict, n: int):
        """After n bytes, while a game is on: a game feels a line that is full. And no friend's Jarvis may keep this computer busy for ever with next to nothing."""
        since, so_far = self._paces.get(b["id"], (self.clock(), 0))
        if self.clock() - since > PACED:
            if so_far + n < PACED * SLOWEST:
                raise LineLost("next to nothing comes")
            since, so_far = self.clock(), 0
        self._paces[b["id"]] = since, so_far + n
        if self.playing():
            self.sleep(n / (self.pace * 1e6))

    # ---------- sending ----------
    @staticmethod
    def _same(f: dict) -> bool:
        try:
            at = os.stat(f["path"])
        except OSError:
            return False
        return (at.st_size, at.st_mtime_ns) == (f["size"], f["time"])

    def _give(self, b: dict, line):
        hello = self._words(line, HASHING)
        have = hello.get("have")
        if not (isinstance(have, list) and len(have) == len(b["files"]) and all(type(n) is int and 0 <= n <= f["size"] for n, f in zip(have, b["files"]))):
            raise LineLost("no sense in it")
        with self._lock:
            if b["state"] == "offered":
                b.update(state="going", at=self.talk.now().isoformat(timespec="seconds"))
            b["tried"] = 1
            self._keep()
        self._done[b["id"]] = (sum(have), sum(have), self.clock(), line.direct)
        for i, f in enumerate(b["files"]):
            start, again = have[i], False
            while True:
                if b.get("given", 0) > 3 * self._size(b) + 100 * CHUNK:
                    raise Over(f"{self._name(b)}'s Jarvis keeps asking for {b['called']} again, {self.user}, so I stopped.")
                if not (self._same(f) and self._one(b, line, i, f, start)):
                    line.say({"cannot": "changed"})
                    self._listen(line)
                    raise Over(f"{f['name']} has changed or gone since you had me send it, {self.user}, so I stopped. Tell me again and {self._name(b)} gets it as it is now.")
                said = self._words(line, HASHING)
                if said.get("ok") == i:
                    break
                if said.get("again") != i or again:
                    raise LineLost("it wouldn't arrive whole")
                again, start = True, 0
                at = self._done[b["id"]]
                self._done[b["id"]] = (at[0] - f["size"], *at[1:])
        self._there(b)

    def _one(self, b: dict, line, i: int, f: dict, start: int) -> bool:
        """Send one file from there on. False if it isn't what was offered any more."""
        try:
            return self._pour(b, line, i, f, start)
        except OSError as e:
            print(f"[beam] couldn't read it: {e.__class__.__name__}")
            return False

    def _pour(self, b: dict, line, i: int, f: dict, start: int) -> bool:
        h, at = hashlib.sha256(), 0
        with open(f["path"], "rb") as src:
            while at < start and (piece := src.read(min(CHUNK, start - at))):
                h.update(piece)
                at += len(piece)
            line.say({"file": i, "from": start})
            while at < f["size"]:
                piece = src.read(min(SMALL if self.playing() else CHUNK, f["size"] - at))
                if not piece:
                    return False  # it has got shorter
                h.update(piece)
                line.send(piece, HASHING)  # they may still be going over what they have
                at += len(piece)
                b["given"] = b.get("given", 0) + len(piece)
                so_far, *more = self._done[b["id"]]
                self._done[b["id"]] = (so_far + len(piece), *more[:2], line.direct)
                self._hold_back(b, len(piece))
        if not self._same(f):
            return False
        line.say({"sha": h.hexdigest()})
        return True

    @staticmethod
    def _listen(line):
        """Until they hang up, so that the last thing said arrives."""
        with contextlib.suppress(LineLost):
            line.hear(10)

    @staticmethod
    def _words(line, timeout: float = 60) -> dict:
        got = line.hear(timeout)
        if not isinstance(got, dict):
            raise LineLost("words were due")
        return got

    def _there(self, b: dict):
        """All of it is there."""
        with self._lock:
            if not self._on(b):
                return
            self.beams = [x for x in self.beams if x is not b]
            self._keep()
        self.lines.over(KIND, b["id"])
        self._done.pop(b["id"], None)
        self.talk._note(f"{self._name(b)} has {b['called']} now, {self.user}.")

    # ---------- receiving ----------
    def _into(self, b: dict) -> Path:
        return Path(b.get("into") or (self.downloads or downloads()) / safe_name(f"From {self._name(b)}"))

    def _part(self, b: dict, i: int) -> Path:
        return self._into(b) / f".{b['id']}-{i}.part"

    def _have(self, b: dict, i: int) -> int:
        f = b["files"][i]
        if f.get("path"):
            return f["size"]
        try:
            n = self._part(b, i).stat().st_size
        except OSError:
            return 0
        return n if n <= f["size"] else 0

    def _short(self, b: dict) -> int:
        """How many bytes the disk is short of, or 0."""
        at = self._into(b)
        while not at.exists() and at != at.parent:
            at = at.parent
        need = sum(f["size"] - self._have(b, i) for i, f in enumerate(b["files"]))
        return max(0, need + ROOM - shutil.disk_usage(at).free)

    def _get(self, b: dict, line):
        if not b.get("into"):
            b["into"] = str(self._into(b))  # it stays there, whatever the friend is called later
        self._into(b).mkdir(parents=True, exist_ok=True)
        if self._short(b):
            raise self._no_room(b)
        have = [self._have(b, i) for i in range(len(b["files"]))]
        self._done[b["id"]] = (sum(have), sum(have), self.clock(), line.direct)
        line.say({"have": have})
        for i, f in enumerate(b["files"]):
            for go in (1, 2):
                if self._one_in(b, line, i, f):
                    line.say({"ok": i})
                    break
                if go == 2:
                    raise LineLost("it came damaged twice")
                line.say({"again": i})
        self._listen(line)  # they hang up once they've heard

    def _cannot(self, b: dict, said: dict):
        if "cannot" in said:
            raise Over(f"What {self._name(b)} was sending has changed there meanwhile, {self.user}, so I've let it go. They can send it again.")

    def _one_in(self, b: dict, line, i: int, f: dict) -> bool:
        """Whether that file came whole, and has its name now."""
        said = self._words(line, HASHING)
        self._cannot(b, said)
        start, part, h = said.get("from"), self._part(b, i), hashlib.sha256()
        if said.get("file") != i or type(start) is not int or start not in (0, self._have(b, i)):
            raise LineLost("not the one that was due")
        if not f.get("path"):
            with open(part, "r+b" if start else "wb") as out:
                while (at := out.tell()) < start:
                    piece = out.read(min(CHUNK, start - at))
                    if not piece:
                        raise LineLost("the partial file got shorter")
                    h.update(piece)
                while at < f["size"]:
                    piece = line.hear(120 if self.playing() else 60)
                    if isinstance(piece, dict):
                        self._cannot(b, piece)
                        raise LineLost("a piece was due")
                    if at + len(piece) > f["size"]:
                        raise LineLost("more than was offered")
                    out.write(piece)
                    h.update(piece)
                    at += len(piece)
                    so_far, *more = self._done[b["id"]]
                    self._done[b["id"]] = (so_far + len(piece), *more[:2], line.direct)
                    self._hold_back(b, len(piece))
        said = self._words(line)
        self._cannot(b, said)
        if f.get("path"):
            return True
        if said.get("sha") != h.hexdigest():
            part.unlink(missing_ok=True)
            so_far, *more = self._done[b["id"]]
            self._done[b["id"]] = (max(0, so_far - f["size"]), *more)
            return False
        from_the_internet(part)
        with self._lock:
            if not self._on(b):
                raise Over()
        to = self._name_it(part, f["name"])
        with self._lock:
            if not self._on(b):  # called off that very moment
                to.unlink(missing_ok=True)
                raise Over()
            f["path"] = str(to)
            self._keep()
        return True

    def _name_it(self, part: Path, name: str) -> Path:
        """Its real name, and never over another file, however late that one comes."""
        until = time.monotonic() + 15
        while True:
            to = _free(part.parent, name)
            try:
                if sys.platform == "win32":
                    os.rename(part, to)  # fails there if the name is taken
                    return to
                try:
                    os.link(part, to)
                except FileExistsError:
                    raise
                except OSError:  # a disk without links, as a USB stick
                    os.rename(part, to)
                else:
                    os.unlink(part)
                return to
            except FileExistsError:
                pass
            except PermissionError:  # Windows is still looking at what has just been written
                if time.monotonic() > until:
                    raise
                self.sleep(0.3)

    def _landed(self, b: dict):
        with self._lock:
            if not self._on(b) or b["state"] == "here":
                return
            b.update(state="here", told=0, at=self.talk.now().isoformat(timespec="seconds"), paths=[f["path"] for f in b["files"]])
            self._keep()
        self.lines.over(KIND, b["id"])
        self._done.pop(b["id"], None)
        with contextlib.suppress(NotSent):  # in case the line went before they've heard
            self.talk.friends.send(b["who"], KIND, {"do": "got", "id": b["id"]})
        self.finished(f"took {self._what(b)} from {self._name(b)}", [Path(p) for p in b["paths"]])

    # ---------- by himself ----------
    def due(self) -> tuple | None:
        """As FriendTalk.due: the next one to tell the user about."""
        now = self.talk.now()
        for b in list(self.beams):
            if b["state"] == "here" and not b["told"]:
                return self._arrival(b), None, lambda b=b: self._heard_arrival(b)
            if b["state"] != "came" or b["told"] > 1 or b["told"] and now - datetime.fromisoformat(b["last"]) < AGAIN:
                continue
            told = [t for t in self._told.get(b["who"], []) if now - t < timedelta(days=1)]
            if len(told) >= MOST_TOLD:
                continue
            text = self._asks(b)
            over = not text.endswith("?")
            return text, None if over else lambda b=b, text=text: self._ask(b, text), lambda b=b, over=over: self._heard(b, over)
        return None

    def _heard(self, b: dict, over: bool):
        now = self.talk.now()
        with self._lock:
            self._told[b["who"]] = [t for t in self._told.get(b["who"], []) if now - t < timedelta(days=1)] + [now]
            b["told"], b["last"] = b["told"] + 1, now.isoformat(timespec="seconds")
            self._keep()
        if over:
            self._drop(b)

    def _arrival(self, b: dict) -> str:
        fs, what = b["files"], self._what(b)
        name = f", called {self._called(fs[0]['name'])}" if len(fs) == 1 else ""
        return f"What {self._name(b)} sent is here, {self.user}: {what}{name}. It's in Downloads, in {Path(b['into']).name}."

    def _heard_arrival(self, b: dict):
        with self._lock:
            b["told"] = 1
            self._keep()
        files, p = self.files(), Path(b["paths"][0])
        if files and len(b["paths"]) == 1 and p.is_file() and not kind_of(p.name).startswith("a program"):  # so that "open it" is about it
            at = p.stat()
            files.found(File(str(p), at.st_mtime, at.st_mtime))

    def run(self):
        while not self._stop.wait(2):
            try:
                self.tend()
            except Exception as e:
                print(f"[beam] {e.__class__.__name__}: {e}")

    def start(self):
        threading.Thread(target=self.run, name="friends' files, again", daemon=True).start()

    def close(self):
        self._stop.set()
        self.lines.close()


def make_friend_beam(cfg, brain) -> FriendBeam | None:
    """With `friends:` in config.yaml. None without a way to friends."""
    talk = brain.friend_talk
    if not talk:
        return None
    from .friend_line import make_lines
    from .which_file import one

    try:
        pace = float((cfg.raw.get("friends") or {}).get("pace_in_games", 0.5))
    except (TypeError, ValueError):
        pace = 0.5

    def draft(said: str):
        found = one(said, brain.files, brain.ias) if re.search(r"\b(?:ia|internal assessment|tok essay)\b", said, re.I) else None
        return found and found.path
    return FriendBeam(talk, make_lines(cfg, talk.friends), talk.path and talk.path.with_name(".jarvis_friend_beams.json"), lambda: brain.clips, lambda: brain.files, brain._files_in_front,
                      lambda: brain.gaming.playing if brain.gaming else None, min(1000.0, max(0.05, pace)), finished=lambda what, files: talk.runner.deeds.finished(what, files), draft=draft)
