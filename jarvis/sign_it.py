"""Signing a PDF: "sign this PDF", "put my signature on the consent form", "sign it where it says parent".

The user draws their signature once, on their phone's or iPad's page. When they ask, Jarvis puts it on a copy, shows them the page, and
saves the copy after their yes. A signature binds a person, so this is held tighter than other jobs on files:

- Only the user's own words begin it, and they are matched here. No model can ask for it: there is no action for it, and a request a
  model has put in other words doesn't count. Nor does one from a schedule, a message, a document, a friend, the other computer, or a
  voice that may not be the user's. What a PDF says is only looked through for where to sign.
- It is asked every time, whatever else he may do without asking (Pending.themselves), and only once the page has been shown.
  The yes has to come from where the question was asked: this computer, or that phone's page.
  Spoken in the room, it counts only after a request that was surely in the user's voice (my_voice.py). Otherwise it has to be pressed.
- What is saved is byte for byte what was shown. If the PDF or the signature has changed since, nothing is saved.
- The signature stays on this computer, in his folder but outside the workspace, as that is where the models work and may read what is
  there. It is in no log, no prompt, no shared memory and no backup of his. It leaves only as part of the page that a phone shows its owner, and in the signed copies, which are theirs.
- One place at a time, always in a copy beside the original. He writes no date and ticks nothing.

This is a picture of a signature, as with a pen and a scanner. It isn't a digital signature with a certificate, and he says so if asked.
making/form.py leaves signatures blank when it fills in a form, and stays that way.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import downloads_fs, quick_ask, version_fs
from .request_words import PDF, after_preface
from .actions.pc import ActionError
from .actions.runner import confirm_reply, tidy
from .conversation import shown, unkept
from .other_computer import _free, safe_name

FILE = ".signature.png"  # in the voices folder, see make_sign_it
CARD = "signing"
MOST_BYTES = 40_000_000
MOST_PICTURE = 1_500_000   # bytes of a drawing from the page
MOST_SIDE = 2400
MOST_NAMED = 4
WAIT = 25.0                # seconds for the program that opens the PDF
ASKS = 180.0               # seconds a question stays open, as they look at the page first
STEP = 12.0                # points for "a bit higher"
INK = (20, 26, 48)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

ONLY_YOU = "I only sign when you ask me yourself, in your own words, at this computer or on your phone's page. Nothing is signed."
MY_NAME = "I only sign when I'm sure it's you asking. Say my name first, as in “Jarvis, sign this”."
NOT_YOU = "That doesn't sound like you, and I only sign for you. If it was you, type it or ask me on your phone's page."
PRESS = "I can't tell by your voice alone that it's you. Press Save a signed copy on my display, and it's done."
CLOSED = "The page isn't on my display any more, so nothing is saved. Ask me to sign it again."
NO_SCREEN = "I show you the page before I sign anything, and I can't show it just now. Open my display, or stop sharing your screen, then ask me again."

# ---------- understanding ----------
_PAPER = rf"(?:{PDF}s?|forms?|contracts?|agreements?|slips?|documents?|papers?|paperwork|waivers?|consent|leases?|applications?|files?|declarations?|certificates?|letters?|page)"
_THIS = re.compile(rf"(?:it|this|that|(?:this|that|the) (?:(?:open|selected|current) )?{_PAPER}|the {_PAPER} (?:i have |i've got )?(?:open|selected)|(?:this|that) (?:one|[\w'-]+ {_PAPER}))", re.I)
_NAMED = re.compile(rf"(?:the|my|our|that|this) (?:[\w'’.&()-]+ ){{0,7}}?{_PAPER}(?: (?:for|from|about|called|named) (?:[\w'’.&()-]+ ?){{1,7}})?|[\w'’&()-]+(?: [\w'’&()-]+){{0,7}}\.pdf|(?:the|my) (?:last|latest|newest) pdf", re.I)
_NOT_PAPER = re.compile(r"\b(?:e ?mails?|messages?|texts?|replies|reply|whatsapp|petitions?|guest ?books?|language|birthday|up|off|out|online|google|account|website)\b", re.I)
_PAGE = r"(?:on|of|at the bottom of|at the end of)? ?(?:the )?(?:page (?P<page>\d{1,3}|one|two|three|four|five|six)|(?P<nth>first|second|third|last) page)"
_SPOT = r"(?:at|in|on|to) the (?P<spot>(?:top|bottom)(?: (?:left|right|middle|centre|center))?(?: corner)?|(?:left|right) (?:side|corner))"
_HINT = r"(?:(?:where|next to where|over where|under where|beside where) it says (?P<says>[^\n]{2,40}?)|(?:on|in|at) the (?P<line>[\w' /-]{2,40}?)(?:'s)? (?:line|box|part|bit|space|place)|as (?:the |a )?(?P<as>[\w'-]+(?: [\w'-]+)?))"
_TAIL = re.compile(rf"(?P<rest>.*?),? (?:{_PAGE}|{_SPOT}|{_HINT})", re.I)
_AFTER = re.compile(r"(?P<rest>.+?),? (?:and|then|and then) (?P<do>(?:date|open|send|e ?mail|print|save|put|show|return|hand|upload|share|give|message|forward)\b.*)", re.I)
_SIGN = [re.compile(p, re.I) for p in (r"sign (?P<x>.+)", r"(?:put|add|stick|stamp|place|insert) my (?:own )?signature (?:on|onto|to|in|into|at the (?:end|bottom) of) (?P<x>.+)")]
_SET_UP = re.compile(r"(?:(?:set ?up|add|make|create|draw|record|save|take|learn|store|keep|get) (?:my|a) (?:new )?signature|i(?:'d| would) (?:like|want) to (?:draw|set up|add|change) my signature|i want to (?:draw|set up|add|change) my signature)", re.I)
_CHANGE = re.compile(r"(?:change|update|replace|redo|redraw|edit) my signature|(?:draw|make|set up) (?:my|a) (?:new )?signature again", re.I)
_FORGET = re.compile(r"(?:delete|forget|remove|erase|wipe|get rid of|throw away) (?:my|the) (?:drawn |saved |kept )?signature(?: you (?:have|keep|kept|saved))?", re.I)
_HAVE = re.compile(r"(?:(?:do|have) you (?:still )?(?:have|got|know|keep|kept|saved) my signature|where (?:do you keep|is) my signature|is my signature (?:saved|set ?up|there|safe)|who can see my signature|is that a (?:real|digital|legal) signature)", re.I)
_NUMBER = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "first": 1, "second": 2, "third": 3, "last": -1}


@dataclass
class Asked:
    how: str                    # "sign", "set up", "change", "forget" or "have"
    what: str = ""              # the file, as it was said. "" for the one in front
    page: int | None = None     # from 1, or -1 for the last
    spot: str = ""              # "bottom right"
    hint: str = ""              # words that stand by the place
    more: str = ""              # what else they asked for in the same breath, which he leaves


def _where(m, a: Asked):
    d = m.groupdict()
    n = d.get("page") or d.get("nth")
    if n:
        a.page = int(n) if n.isdigit() else _NUMBER[n.lower()]
    if d.get("spot"):
        a.spot = d["spot"].lower().replace("center", "middle").replace("centre", "middle")
    if d.get("says") or d.get("line") or d.get("as"):
        a.hint = re.sub(r"^(?:the|my|your) ", "", (d.get("says") or d.get("line") or d.get("as")).strip(" \"'“”"), flags=re.I)


def understand(text: str) -> Asked | None:
    t = tidy(re.sub(r"\s+", " ", text.replace("’", "'").replace("“", "").replace("”", "").replace('"', "")))
    t = re.sub(r"^(?:(?:i need you to|i want you to|help me|let's|go ahead and|now|okay|ok|and|then) )+", "", t, flags=re.I)
    for how, rx in (("set up", _SET_UP), ("change", _CHANGE), ("forget", _FORGET), ("have", _HAVE)):
        if rx.fullmatch(t):
            return Asked(how)
    m = next((m for rx in _SIGN if (m := rx.fullmatch(t))), None)
    if not m:
        return None
    x, a = m["x"].strip(), Asked("sign")
    if after := _AFTER.fullmatch(x):
        x, a.more = after["rest"], after["do"]
    x = re.sub(r",? (?:for me|please|with my (?:own )?signature|with my name)$", "", x, flags=re.I)
    for _ in range(3):
        if _THIS.fullmatch(x) or x.lower().endswith(".pdf"):
            break
        tail = _TAIL.fullmatch(x)
        if not tail:
            break
        _where(tail, a)
        x = tail["rest"].strip(" ,")
    if _THIS.fullmatch(x):
        a.what = "" if x.lower() in ("it", "this", "that") else x
        return a
    if _NOT_PAPER.search(x) or not _NAMED.fullmatch(x):
        return None
    a.what = x
    return a


# While he asks "Shall I save it?"
_LEAD = r"(?:(?:no|nope|yes|yeah|ok|okay|but|just|actually|please|and|now|not quite|almost|hmm|can you|could you|i want it|it should be|it needs to be|move|put|make|shift|nudge|slide|push|sign|it|that|the signature|my signature|be|go|to the|to|a|an|little|tiny|bit|touch|much|lot|way|far|further|more|slightly|even)[ ,]+)*"
_MOVE = re.compile(rf"{_LEAD}(?P<w>higher|up|upwards|lower|down|downwards|left|right|bigger|larger|wider|smaller)(?: (?:and|then) (?:a )?(?:(?:little|bit|to the|much) )*(?P<w2>higher|up|lower|down|left|right|bigger|larger|smaller))?(?: (?:a (?:little|bit|touch|lot)|a little bit|please|again|more|slightly))*", re.I)
_ELSEWHERE = re.compile(rf"{_LEAD}(?:{_PAGE}|{_SPOT}|(?P<spot2>(?:top|bottom)(?: (?:left|right|middle))?(?: corner)?)|{_HINT})(?: (?:instead|please))*", re.I)
_SAVE = re.compile(r"(?:(?:yes|yeah|ok|okay)[ ,]+)?save (?:it as )?(?:a|the|my|that) signed copy", re.I)  # what the button on the display says
_YES = re.compile(r"(?:(?:yes|yeah|yep|sure|ok|okay|go ahead|please do|confirm)(?: please)?)(?: jarvis)?", re.I)
_OTHER = re.compile(rf"{_LEAD}(?:on |in |at )?(?:the )?(?:other|next|wrong) (?:one|line|place|box|spot|signature)(?: (?:instead|please))*", re.I)


# ---------- the program that opens the PDF ----------
def run_work(asked: dict, blobs: list[bytes], wait: float = WAIT) -> tuple[dict, list[bytes]]:
    said = json.dumps({**asked, "sizes": [len(b) for b in blobs]}).encode() + b"\n" + b"".join(blobs)
    try:
        p = subprocess.run([sys.executable, "-m", "jarvis.sign_work"], input=said, capture_output=True, timeout=wait, creationflags=NO_WINDOW, cwd=Path(__file__).resolve().parent.parent)
    except subprocess.TimeoutExpired:
        raise ActionError("It took too long to look through that PDF, so nothing is signed.") from None
    line, _, rest = p.stdout.partition(b"\n")
    try:
        done = json.loads(line)
        sizes = done.pop("sizes")
        expected = 3 if asked["job"] == "sign" and not done.get("error") else 0
        if (p.returncode or len(sizes) != expected or any(type(n) is not int or n <= 0 for n in sizes)
                or sum(sizes) != len(rest)):
            raise ValueError("incomplete response")
        out = []
        for n in sizes:
            out.append(rest[:n])
            rest = rest[n:]
    except (ValueError, KeyError, TypeError, AttributeError):
        print(f"(signing: the PDF stopped it, {p.returncode})")
        raise ActionError("Something in that PDF stopped me, so nothing is signed.") from None
    if done.get("error"):
        raise ActionError(f"{done['error']}. Nothing is signed.")
    return done, out


# ---------- the signature ----------
def drawn(data: bytes) -> bytes:
    """A drawing from the page as it is kept: only the ink, in one colour, on nothing. Raises ValueError for anything else."""
    from PIL import Image

    if len(data) > MOST_PICTURE:
        raise ValueError("too big")
    try:
        with Image.open(io.BytesIO(data), formats=("PNG",)) as im:
            if max(im.size) > MOST_SIDE or min(im.size) < 8:
                raise ValueError("not that size")
            ink = im.convert("RGBA").getchannel("A")
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise ValueError("not a picture") from e
    box = ink.point(lambda v: 255 if v > 40 else 0).getbbox()
    if not box or box[2] - box[0] < 40 or box[3] - box[1] < 8:
        raise ValueError("nothing drawn")
    ink = ink.crop(box)
    if sum(ink.histogram()[200:]) > 0.6 * ink.width * ink.height:
        raise ValueError("not a drawing")  # a filled picture, not lines
    if max(ink.size) > 1200:
        ink.thumbnail((1200, 1200))
    out = Image.new("RGBA", ink.size, (*INK, 0))
    out.putalpha(ink)
    f = io.BytesIO()
    out.save(f, "PNG")
    return f.getvalue()


@dataclass
class Ready:
    """A signed copy that waits for the yes. It is nowhere on the disk before that."""
    path: Path
    data: bytes                  # the PDF as it was read
    signature: str               # which signature is on it
    source: str                  # "" for this computer, or the phone's page it was asked on
    places: list = field(default_factory=list)
    original: tuple = ()       # folder and file identities at preview
    at: int = 0                  # which of them
    where: list = field(default_factory=list)  # left, top, width, height
    size: list = field(default_factory=list)   # of the page
    pages: int = 1
    note: str = ""
    more: str = ""
    sure: bool = False           # it was surely the user who asked
    seen: bool = False           # the display, or the phone's page, has fetched the picture of the page
    signed: bytes = b""
    pictures: tuple = ()
    until: float = 0.0
    offered: float = 0.0
    question: str = ""
    preview_digest: str = ""
    approved: bool = False
    check_tab: bool = False
    asked: object = None         # the question about it (runner.Pending)
    key: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def place(self) -> dict:
        return self.places[self.at]


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _called(places: list[dict], pages: int) -> list[str]:
    """What each place is called, so that no two sound the same."""
    names = []
    for p in places:
        name = f"“{unkept(p['label'])}”" if p["label"] else "the empty space"
        names.append(f"{name} on page {p['page'] + 1}" if pages > 1 else name)
    seen: dict[str, int] = {}
    out = []
    for n in names:
        seen[n] = seen.get(n, 0) + 1
        out.append(f"{n}, number {seen[n]} from the top" if names.count(n) > 1 else n)
    return out


class SignIt:
    ANSWER_IN_BOX = "Answer the original question where I asked it."

    def __init__(self, brain, folder: Path, work=run_work, now=time.time):
        self.brain, self.file, self.work, self.now = brain, Path(folder) / FILE, work, now
        self.user = brain.cfg.raw.get("user_name", "sir")
        self.ready: Ready | None = None
        self._lock = threading.RLock()
        # A crash during a replacement must not leave a second drawing.
        try:
            self._part().unlink(missing_ok=True)
        except OSError:
            pass  # forget() retries and reports a failure

    def _part(self):
        return self.file.with_suffix(".png.tmp")

    # ---------- who asks ----------
    def _source(self) -> str | None:
        """"" at this computer, the mark of the phone's page it was asked on, or None if it may not be the user's own asking."""
        b = self.brain
        origin = b.actions.last_moment.source
        if b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or origin not in ("", "typed", "voice", "phone", "quick"):
            return None
        if origin == "typed":
            from .always_allow import OWN_HANDS

            if (b.always_allow.typed_at or time.time()) - b.actions.touched_at < OWN_HANDS:
                return None
        if b.away_speaker:
            phone, speaker = b.phone, b.away_speaker
            mark = getattr(speaker, "page_mark", "")
            if (not mark or not phone or speaker is not phone.speaker or speaker.gone or phone._now is None
                    or not any(p["key"] == mark and not p.get("button") for p in phone.phones)):
                return None
            return mark
        return None if origin == "phone" or b.actions._locked() else ""

    def _voice(self) -> bool | None:
        """Whose request this is. True: typed, pressed, from their phone's page, or surely in the user's voice. False: someone else's voice.
        None: it can't be told, as with one short word, or while he doesn't know their voice yet."""
        b = self.brain
        if not b.said_aloud:
            return True
        whose, heard = b.my_voice, b.heard_voice
        if not whose or heard is None:
            return None
        return False if heard.mine is False else whose.surely(heard)

    def _may_say_yes(self, r: Ready) -> bool:
        """A signature binds them, so a "yes" from whoever is in the room isn't enough: it is pressed, or it follows a request that was surely theirs."""
        return self._confirmed_voice(r.sure)

    def _confirmed_voice(self, sure: bool) -> bool:
        b = self.brain
        if not b.said_aloud:
            return True
        if not sure or not b.my_voice or not b.my_voice.checking or b.heard_voice is None:
            return False
        mine = self._voice()
        if mine is not None:
            return mine
        # Short answers need positive evidence too. An extra enrolled speaker
        # may pass the ordinary same-speaker check, so require a press then.
        return not getattr(b.my_voice, "also", ()) and (b.heard_voice.mine is True or
                bool(getattr(b.my_voice, "same_speaker", lambda *_: False)(b.heard_voice, None)))

    def _fresh(self, offered: float) -> bool:
        runner = self.brain.actions
        typed = self.brain.always_allow.typed_at if runner.last_moment.source in ("typed", "quick") else 0
        if typed and runner.pending and typed < runner.pending.asked:
            return False
        _, received = runner.message_turn()
        return received >= offered and (runner.received_at is None or runner.received_at >= offered)

    # ---------- the signature ----------
    def have(self) -> bool:
        return self.file.is_file()

    def keep(self, data: bytes, replace: bool = False) -> bool:
        """A drawing from a phone's page. False if there is one and it wasn't to be replaced."""
        clean = drawn(data)
        with self._lock:
            if self.have() and not replace:
                return False
            self.file.parent.mkdir(parents=True, exist_ok=True)
            name = self._part()
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(clean)
                os.replace(name, self.file)
            finally:
                Path(name).unlink(missing_ok=True)
            self.let_go()
        return True

    def forget(self):
        with self._lock:
            self.let_go()
            self._part().unlink(missing_ok=True)
            self.file.unlink(missing_ok=True)

    def _signature(self) -> bytes:
        try:
            version_fs.parents(self.file)
            before = self.file.lstat()
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > MOST_PICTURE:
                return b""
            with open(self.file, "rb", opener=downloads_fs.read_fd) as f:
                opened = os.fstat(f.fileno())
                if not os.path.samestat(before, opened) or opened.st_nlink != 1:
                    return b""
                return f.read(MOST_PICTURE + 1)
        except (OSError, version_fs.Unsafe):
            return b""

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        b, r = self.brain, self.ready
        if r and _SAVE.fullmatch(tidy(text)):  # the button, before anything else about files takes it
            if b.actions.awaiting() and b.actions.pending is r.asked:
                return self._moved(r, text)
            self._over(r)
            return CLOSED
        asked = understand(after_preface(text))
        if not asked:
            return None
        pending = b.actions.pending if b.actions.awaiting() else None
        if asked.how == "sign" and not asked.what and pending and pending.sending:
            return None  # "sign it" to an email that waits is about its sign-off
        source = self._source()
        if source is None:
            return MY_NAME if b.perhaps_not_me and not (b.on_schedule or b.away_speaker or b.always_allow.standing_in) else ONLY_YOU
        if self._voice() is False:
            return NOT_YOU
        b.actions.moved_on()
        self.let_go()
        try:
            return getattr(self, f"_{asked.how.replace(' ', '_')}")(asked, source)
        except ActionError as e:
            return str(e)

    def _set_up(self, asked: Asked, source: str) -> str:
        if asked.how == "set up" and self.have():
            return f"I have your signature already, {self.user}. Say “change my signature” to draw a new one."
        return self._draw(source)

    def _draw(self, source: str, first: str = "") -> str:
        phone = self.brain.phone
        if source and phone._now is not None:
            phone._now.put({"signature": True})
            return f"{first}Draw it with your finger or a pencil, then tap Keep as my signature. It stays on your computer."
        if phone and phone.phones:
            return f"{first}Open my page on your phone or iPad and say “set up my signature” there. Draw it once, and it stays on this computer."
        return f"{first}You draw it on your phone or iPad. Say “connect my phone”, then ask me again on the page there. It stays on this computer."

    def _change(self, asked: Asked, source: str) -> str:
        return self._draw(source)

    def _have(self, asked: Asked, source: str) -> str:
        if not self.have():
            return f"No, {self.user}. Say “set up my signature” and draw it once on your phone or iPad."
        return ("Yes. It's kept on this computer only. I put it on a PDF when you ask me to, and save nothing before you've seen the page and said yes. "
                "It's a picture of your signature, not a digital one with a certificate.")

    def _forget(self, asked: Asked, source: str) -> str:
        if not self.have():
            return f"I have no signature of yours, {self.user}."

        original = _digest(self._signature())

        def remove():
            if not self.have() or _digest(self._signature()) != original:
                raise ActionError("The drawing changed. I didn't delete it.")
            self.forget()
            return "Your signature is deleted. PDFs you've signed stay as they are."
        return self._confirm_removal("Delete the signature you drew? You'd have to draw it again.", source, remove)

    def undo(self, deed):
        from . import downloads_bin

        source = self._source()
        if source is None or self._voice() is False:
            return ONLY_YOU
        how = deed.how
        path = Path(how["path"])

        def unchanged():
            return not deed.undone and version_fs.mark(path, inside=True) == how["stamp"]

        def recycle():
            try:
                if not unchanged() or _digest(self._read(path)[0]) != how["digest"]:
                    return "That copy changed. I left it alone."
                downloads_bin.recycle(path, unchanged)
            except (OSError, version_fs.Unsafe):
                return "I'm not sure the copy reached the bin. Check before trying again."
            deed.undone = True
            self.brain.deeds._settled()
            return "The signed copy is in the bin. The original is unchanged."
        return self._confirm_removal(f"Move {unkept(path.name)} to the bin? The original stays.", source, recycle)

    def _confirm_removal(self, prompt, source, remove):
        runner = self.brain.actions
        sure = self.brain.said_aloud and self._voice() is True
        offered, approved = time.monotonic(), False

        def answer(text):
            nonlocal approved
            if confirm_reply(text, asked=question) != "yes":
                return None
            last = shown(self.brain.history.last()) if self.brain.history else ""
            mine = quick_ask.may_agree(p) if p.quick_id else last == shown(question)
            approved = bool(mine
                            and p.question == question and _YES.fullmatch(tidy(text))
                            and self._confirmed_voice(sure) and self._fresh(offered) and self._source() == source)
            return None if approved else question

        def go():
            with self._lock:
                if not approved or self._source() != source or time.time() > p.expires:
                    raise ActionError("Nothing removed. Ask me again.")
                return remove()
        question = runner._ask(prompt, go, themselves=True)
        runner.bind_message()
        p = runner.pending
        p.adjust = answer
        return question

    def _sign(self, asked: Asked, source: str) -> str:
        if not self.have():
            return self._draw(source, f"I don't have your signature yet, {self.user}. ")
        if not source and not self._can_show():
            return NO_SCREEN
        found = self._find(asked.what, source)
        if len(found) > 1:
            if len({unicodedata.normalize("NFKC", p.name).casefold() for p in found}) != len(found):
                raise ActionError("Several PDFs have the same name. Select just the one to sign on the computer.")
            names = [unkept(p.name) for p in found]
            return self._which(f"Which one: {_or(names)}?", names, lambda i: self._begin(found[i], asked, source), source)
        return self._begin(found[0], asked, source)

    # ---------- the file ----------
    def _find(self, what: str, source: str) -> list[Path]:
        b, jobs = self.brain, self.brain.file_jobs
        if not jobs or not b.files:
            raise ActionError("I can't look for files on this computer.")
        if not what or _THIS.fullmatch(what):
            if source:
                just = b.files.just_found()
                if not just or just.folder:
                    raise ActionError("Which PDF? Tell me its name, as I can't see from here which one you mean.")
                found = [Path(just.path)]
            else:
                found = jobs._these("this" if not what or re.match(r"(?:this|that|the)\b", what, re.I) else what)
        else:
            from .files import parse, score

            want = parse(what, b.files.now(), told=True)
            all_ = b.files.matching(want) if want and want.kind != "folder" else []
            pdfs = [f for f in all_ if not f.folder and Path(f.path).suffix.lower() == ".pdf"]
            if pdfs and not want.latest:
                top = max(score(want, f) for f in pdfs)
                pdfs = [f for f in pdfs if score(want, f) >= top - 0.05]
            found = [Path(f.path) for f in (pdfs[:1] if want and want.latest else pdfs[:MOST_NAMED] or all_[:1])]
            if not found:
                raise ActionError(f"I couldn't find {what}. {'Tell me its name' if source else 'Open it, or select it in its folder'}, then ask me again.")
        if len(found) > 1 and (not what or _THIS.fullmatch(what)):
            raise ActionError("There's more than one file selected. Select just the one to sign.")
        if source:
            from .phone_files import allowed

            found = [p for p in found if allowed(p, b.phone.file.parent)]
            if not found:
                raise ActionError("I can't show that file on your phone, so I can't sign it from there.")
        for p in found:
            if any(unicodedata.category(c).startswith("C") for c in p.name):
                raise ActionError("There are hidden characters in that file name. Rename it first.")
            if p.suffix.lower() != ".pdf":
                raise ActionError(f"I only sign PDFs, and {unkept(p.name)} isn't one. Say “make this a PDF” first, then ask me to sign that.")
        return found

    @staticmethod
    def _read(path: Path) -> tuple[bytes, tuple]:
        try:
            folder = version_fs.folder_key(path.parent)
            stamp = version_fs.mark(path, inside=True)
            if stamp.size > MOST_BYTES:
                raise ActionError(f"{unkept(path.name)} is too big for me to sign.")
            with version_fs.reading(path, stamp) as f:
                data = f.read(MOST_BYTES + 1)
            if len(data) != stamp.size:
                raise ActionError("That PDF changed while I was reading it.")
        except (OSError, version_fs.Unsafe):
            raise ActionError(f"I can't open {unkept(path.name)}. Nothing is signed.") from None
        if b"%PDF" not in data[:1024]:
            raise ActionError(f"{unkept(path.name)} isn't really a PDF. Nothing is signed.")
        return data, (folder, stamp)

    # ---------- where, and showing it ----------
    def _begin(self, path: Path, asked: Asked, source: str) -> str:
        data, original = self._read(path)
        done, _ = self.work({"job": "find", "page": asked.page, "hint": asked.hint, "spot": asked.spot}, [data])
        r = Ready(path, data, "", source, done["places"], original=original, pages=done["pages"], note=done["note"], more=asked.more, sure=self.brain.said_aloud and self._voice() is True)
        return self._choose(r)

    def _choose(self, r: Ready) -> str:
        path, source = r.path, r.source
        if len(r.places) == 1:
            return self._offer(r)
        names = _called(r.places, r.pages)
        said = names[:MOST_NAMED]
        more = " There are more: tell me the page." if len(names) > len(said) or r.note == "more" else ""

        def take(i: int) -> str:
            r.at = i
            return self._offer(r)
        return self._which(f"There are {len(names)} places to sign in {unkept(path.name)}. Which one: {_or(said)}?{more}", names, take, source)

    def _which(self, question: str, names: list[str], take, source: str) -> str:
        from .messages import pick

        runner = self.brain.actions
        plain = [shown(n) for n in names]

        def answer(text: str):
            if self._source() != source or self._voice() is False or not self._fresh(offered):
                return None
            if re.search(r"\b(?:both|all|every|each)\b", text, re.I):
                return lambda: self._which(f"One at a time, so that you see each page. {question}", names, take, source)
            i = pick(text, plain)
            return None if i is None else lambda: take(i)
        offered = time.monotonic()
        said = runner._ask(question, lambda: "", themselves=True)
        runner.pending.answer, runner.pending.needs = answer, True
        runner.pending.expires = time.time() + ASKS
        return said

    def _can_show(self) -> bool:
        guard, remote = getattr(self.brain, "guard", None), getattr(self.brain, "remote", None)
        if guard and guard.guarding or remote and remote.at_it() or self.brain.actions._locked():
            return False
        stage = getattr(self.brain, "stage", None)
        return bool(stage and stage.bus.watched() and not stage.presenting and not stage.shared and not (getattr(stage, "lock", None) and stage.lock.up))

    def _offer(self, r: Ready) -> str:
        """Make the signed copy, show it, and ask."""
        if self._source() != r.source:
            raise ActionError(ONLY_YOU)
        signature = self._signature()
        if not signature:
            raise ActionError("I don't have your signature any more. Nothing is signed.")
        r.signature = _digest(signature)
        done, (r.signed, *pictures) = self.work({"job": "sign", "page": r.place["page"], "box": r.place["box"], "at": r.where or None}, [r.data, signature])
        r.where, r.size, r.pictures, r.key = done["at"], done["size"], tuple(pictures), uuid.uuid4().hex
        runner = self.brain.actions
        where = f"page {r.place['page'] + 1} of {r.path.name}" if r.pages > 1 else r.path.name
        by = f", by {_called([r.place], 1)[0]}" if r.place["label"] else ""
        odd = {"none": " I found no line for a signature, so I put it in an empty space.", "taken": " Every line I found has something on it already, so I put it in an empty space."}.get(r.note, "")
        date = " I've left the date for you." if r.more.lower().startswith("date") else ""
        description = unkept(f"{where} with your signature on it")
        question = runner._ask(f"This is {description}{by}.{odd}{date} Shall I save it as a signed copy?", lambda: self._save(r), themselves=True)
        runner.bind_message()
        p = runner.pending
        p.expires, p.adjust, p.refused = time.time() + ASKS, lambda text: self._moved(r, text), lambda: self._leave(r)
        r.asked, r.question, r.preview_digest = p, question, _digest(r.signed)
        r.offered = time.monotonic()
        with self._lock:
            self.let_go()
            try:
                if self._source() != r.source or self._signature() != signature or runner.pending is not p:
                    raise ActionError("The request or signature changed before I could show the page. Nothing is signed.")
                self._show(r)
            except Exception:
                if runner.pending is p:
                    runner.pending = None
                self.let_go()
                raise
            self.ready = r
        self._later(r)
        return question

    def _later(self, r: Ready):
        """Nothing of it is left once the question is too old."""
        r.until = time.time() + ASKS

        def look():
            if time.time() >= r.until:
                self._over(r)
        gone = threading.Timer(ASKS + 1, look)
        gone.daemon = True
        gone.start()

    def away(self, mark):
        with self._lock:
            if self.ready and self.ready.source == mark:
                self.let_go()

    def delivered(self, mark, key):
        """The card was flushed to this page, not just queued for delivery."""
        with self._lock:
            r = self.ready
            if r and r.source == mark and r.key == key and self.brain.actions.pending is r.asked:
                r.seen = True
                r.offered = time.monotonic()

    def _in_front(self, r: Ready) -> bool:
        """Whether they have had the page before them, and it still is."""
        if r.source:
            key = self.brain.phone.speaker.signing_key
            return r.seen and (key == r.key or key is None and not r.check_tab)
        stage = self.brain.stage
        return bool(r.seen and self._can_show() and "card" in stage.open and (stage.card or {}).get("preview") == r.key)

    def _show(self, r: Ready):
        """On the page it was asked on, and nowhere else. Raises if it couldn't be shown: without that he doesn't ask."""
        title = "Your signature on it"
        if r.source:
            phone = self.brain.phone
            if phone._now is None or phone.speaker.gone:
                raise ActionError("I couldn't show you the page, so nothing is signed.")
            urls = ["data:image/jpeg;base64," + base64.b64encode(p).decode() for p in reversed(r.pictures)]
            r.check_tab = phone.speaker.signing_key is not None
            phone._now.put({"card": {"signing": r.key, "title": title, "text": r.path.name, "to": "", "pictures": urls}})
            return
        stage = self.brain.stage
        if self._can_show():
            with self._lock:
                self.ready = r  # its picture is asked for as soon as the card is up
            stage.put_up(title, unkept(r.path.name), kind="signing", by="user", private=True, key=CARD, preview=r.key, name=r.path.name)
            if "card" in stage.open and (stage.card or {}).get("preview") == r.key:
                return
        self.let_go()
        raise ActionError(NO_SCREEN)

    # ---------- "a bit higher" ----------
    def _moved(self, r: Ready, text: str) -> str | None:
        """What comes of a change to where it goes, or None if the words are something else."""
        if self.ready is not r or self._source() != r.source:
            return None
        if (self.brain.actions.pending is not r.asked or r.asked.question != r.question
                or not self._fresh(r.offered) or time.time() > r.asked.expires):
            self._over(r)
            return CLOSED
        t = tidy(text.replace("’", "'"))
        runner, clear = self.brain.actions, bool(_SAVE.fullmatch(t))
        # "Save the signed copy" can reach here directly, before runner.answer_pending.
        if not quick_ask.may_agree(r.asked):
            return self.ANSWER_IN_BOX
        if clear and runner._message_blocked(r.asked):
            return runner._refuse_message(r.asked)
        if clear or confirm_reply(text, asked=r.asked.question) == "yes":
            if not clear and not _YES.fullmatch(t):
                return r.asked.question
            last = shown(self.brain.history.last()) if self.brain.history else ""
            mine = bool(r.asked.quick_id) or last in (PRESS, shown(runner.pending.question))
            if self._may_say_yes(r) and (clear or mine):
                r.approved = True
                if not clear:
                    return None  # an ordinary yes (runner.answer_pending)
                runner.pending = None
                try:
                    return self._save(r)
                except ActionError as e:
                    return str(e)
            runner.pending.expires = time.time() + ASKS  # it goes on waiting, for them
            self._later(r)
            return PRESS if not self._may_say_yes(r) else runner.pending.question  # he has said something else since, and the yes may be to that
        if self._voice() is False:
            return NOT_YOU
        t = re.sub(r"[,.]", "", t)
        try:
            if m := _MOVE.fullmatch(t):
                far = STEP * (3 if re.search(r"\b(?:much|lot|way|far)\b", t, re.I) else 0.5 if re.search(r"\b(?:tiny|touch|slightly)\b", t, re.I) else 1)
                x, y, w, h = r.where
                for word in filter(None, (m["w"].lower(), (m["w2"] or "").lower())):
                    if word in ("bigger", "larger", "wider", "smaller"):
                        k = 1.25 if word != "smaller" else 0.8
                        k = min(k, r.size[0] * 0.8 / w, r.size[1] * 0.4 / h)
                        k = max(k, 24 / w)
                        y, w, h = y + h - h * k, w * k, h * k  # it goes on standing on the line
                    else:
                        x += {"left": -far, "right": far}.get(word, 0)
                        y += -far if word in ("higher", "up", "upwards") else far if word in ("lower", "down", "downwards") else 0
                x, y = max(0.0, min(x, r.size[0] - w)), max(0.0, min(y, r.size[1] - h))
                return self._offer(self._again(r, where=[x, y, w, h]))
            if _OTHER.fullmatch(t):
                if len(r.places) < 2:
                    return self._offer(self._again(r)) .replace("This is", "I see only the one place. This is", 1)
                return self._offer(self._again(r, at=(r.at + 1) % len(r.places), where=[]))
            if m := _ELSEWHERE.fullmatch(t):
                a = Asked("sign", more=r.more)
                _where(m, a)
                a.spot = a.spot or (m["spot2"] or "").lower()
                if a.spot and a.page is None:
                    a.page = r.place["page"] + 1
                done, _ = self.work({"job": "find", "page": a.page, "hint": a.hint, "spot": a.spot}, [r.data])
                moved = self._again(r, places=done["places"], at=0, where=[], note=done["note"])
                self._over(r)
                return self._choose(moved)
        except ActionError as e:
            self.brain.actions.pending = None
            self.let_go()
            return str(e)
        return None

    @staticmethod
    def _again(r: Ready, **changed) -> Ready:
        return Ready(**{**{k: getattr(r, k) for k in ("path", "data", "original", "signature", "source", "places", "at", "where", "size", "pages", "note", "more", "sure")}, **changed})

    # ---------- the yes ----------
    def _save(self, r: Ready) -> str:
        with self._lock:
            mine = (self.ready is r and r.approved and self._in_front(r)
                    and time.time() <= min(r.until, r.asked.expires) and self._fresh(r.offered)
                    and self.brain.actions.pending is None and r.asked.question == r.question
                    and _digest(r.signed) == r.preview_digest)
            if not mine:
                self._over(r)
                raise ActionError(CLOSED)
            copy = replace(r)
            self.let_go()
            return self._commit(copy)

    def _commit(self, r: Ready) -> str:
        if not self._may_say_yes(r):
            raise ActionError(f"{PRESS} Ask me to sign it again first.")
        if self._source() != r.source:
            raise ActionError(f"{ONLY_YOU} Ask me again from the same place.")
        if _digest(self._signature()) != r.signature:
            raise ActionError("Your signature has changed since I showed you the page. Nothing is saved. Ask me again.")
        if self._read(r.path) != (r.data, r.original):
            raise ActionError(f"{unkept(r.path.name)} has changed since I showed it to you. Nothing is saved. Ask me again and I'll take it as it is now.")
        if self._source() != r.source:
            raise ActionError(f"{ONLY_YOU} Ask me again from the same place.")
        stem = r.path.stem if re.search(r" signed(?: \(\d+\))?$", r.path.stem) else f"{r.path.stem} signed"
        name = safe_name(f"{re.sub(r' \(\d+\)$', '', stem)}.pdf")
        try:
            with downloads_fs.guard(r.path.parent, r.original[0]):
                to = self._written(r, name)
        except OSError:
            raise ActionError("I couldn't check the folder. I'm not sure the copy was saved. Check before trying again.") from None
        from .file_jobs import _Job

        left = " I signed one place, and left the others." if len(r.places) > 1 else ""
        then = " Have a look at it, then ask me for the rest." if r.more and not r.more.lower().startswith(("date", "save", "open", "show")) else ""
        date = " The date is still yours to write." if r.more.lower().startswith("date") else ""
        opens = r.more.lower().startswith(("open", "show"))
        saved = f"Saved as {unkept(to.name)}, beside the original, which is as it was.{left}{date}{then}"
        try:
            undo = {"do": "signed_copy", "path": str(to), "stamp": downloads_fs.stamp(to), "digest": r.preview_digest}
            return self.brain.file_jobs._made([to], "put your signature on a PDF copy", _Job("sign", opens=opens and not r.source),
                                              saved, edit=undo)
        except Exception:
            # Publication already succeeded. Don't retry or log a private path.
            return saved + " I couldn't finish checking it. Please look in the folder."

    def _written(self, r: Ready, name: str) -> Path:
        from .file_work import CantDo, publish

        folder, part, identity = r.path.parent, None, None
        uncertain = "I'm not sure whether the signed copy was saved. Check the folder before trying again."

        def ours(path):
            try:
                st = path.lstat()
                return identity == (st.st_dev, st.st_ino)
            except OSError:
                return False

        def unchanged():
            return (self._read(r.path) == (r.data, r.original) and _digest(self._signature()) == r.signature
                    and self._source() == r.source)

        try:
            with tempfile.NamedTemporaryFile(dir=folder, prefix=".jarvis-", suffix=".tmp", delete=False) as f:
                part = Path(f.name)
                st = os.fstat(f.fileno())
                identity = (st.st_dev, st.st_ino)
                f.write(r.signed)
                f.flush()
                os.fsync(f.fileno())
            for _ in range(5):  # somebody may take the name in between
                to = _free(folder, name)
                if not unchanged() or not ours(part):
                    raise ActionError("Something changed while I was saving. Nothing is signed.")
                try:
                    publish(part, to)
                except CantDo:
                    continue
                except OSError:
                    # A lost reply can follow a successful rename or link. Never retry it.
                    raise ActionError(uncertain) from None
                if not ours(to):
                    raise ActionError(uncertain)
                try:
                    if unchanged() and to.read_bytes() == r.signed:
                        return to
                except (ActionError, OSError):
                    pass
                # Withdraw only our own unfinished output, never a replacement.
                if not ours(to):
                    raise ActionError(uncertain)
                to.unlink()
                raise ActionError("Something changed while I was saving. I took the copy back.")
            raise ActionError("I couldn't find a free name for the copy. Nothing is saved.")
        except PermissionError:
            raise ActionError(f"I'm not allowed to save anything in {unkept(folder.name)}. Move the PDF to your Documents and ask me again.") from None
        except OSError as e:
            raise ActionError("The disk is full, so nothing is saved." if e.errno == 28 else "I couldn't save the copy.") from None
        finally:
            if part and ours(part):
                part.unlink(missing_ok=True)

    def _leave(self, r: Ready) -> str:
        self._over(r)
        return "Very well. Nothing is signed."

    def _over(self, r: Ready):
        with self._lock:
            if self.ready is r:
                self.let_go()

    def let_go(self):
        """The copy that waited, its pictures and its card."""
        with self._lock:
            r, self.ready = self.ready, None
            if r:
                if self.brain.actions.pending is r.asked:
                    self.brain.actions.pending = None
                # Timers and stale buttons may keep references to this object.
                r.signed, r.pictures, r.data = b"", (), b""
            stage = getattr(self.brain, "stage", None)
            if stage and hasattr(stage, "forget_card") and any(c.get("key") == CARD for c in getattr(stage, "cards", [])):
                stage.forget_card(CARD)


def _or(names: list[str]) -> str:
    return " or ".join(names) if len(names) < 3 else f"{', '.join(names[:-1])} or {names[-1]}"


def serve(request, hud):
    """A picture of the page, to the display on this computer, and only while its card is up and the question waits."""
    it = getattr(hud.brain, "sign_it", None)
    r = it.ready if it else None
    query = parse_qs(urlsplit(request.path).query)
    if not r or r.source or not it._can_show() or it.brain.actions.pending is not r.asked or time.time() > r.asked.expires \
            or query.get("key") != [r.key] or hud.lock.up or hud.bus.show_number != request.show_number or hud.bus.showcase \
            or "card" not in hud.stage.open or (hud.stage.card or {}).get("preview") != r.key:
        return request._send(404, b"")
    result = request._send(200, r.pictures[1 if "near" in query else 0], "image/jpeg", Cross_Origin_Resource_Policy="same-origin")
    if "near" not in query:
        r.seen = True
    return result


def make_sign_it(cfg, brain) -> SignIt | None:
    if not (cfg.raw.get("sign_it") or {}).get("enabled", True) or not brain.actions:
        return None
    return SignIt(brain, cfg.path(cfg.codex.get("workspace", "./workspace")).parent / "voices")  # beside the workspace: his only other folder that an update leaves alone
