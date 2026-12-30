"""A private review on this computer. The page can only choose, never confirm or supply a file."""
from __future__ import annotations

import base64
from contextlib import closing
import io
from pathlib import Path
import re
import sqlite3
import threading
import uuid

from . import backup_places, downloads_card, photo_bin, photo_finder, photo_scan, screenshot_reader, version_fs
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .conversation import shown, unkept
from .deeds import Deed, KEEP
from .downloads import Downloads
from .downloads_card import number
from .downloads_log import outstanding
from .version_diff import size

CARD = "photo-review"
FIND = re.compile(r"(?:find|check for|look for|show me) (?:my |the )?"
                  r"((?:double|duplicate|similar|blurry|blurred|black)(?: and (?:double|duplicate|blurry|blurred|black))?) "
                  r"(?:photos|pictures)(?: (?:in|under|from) (.+))?", re.I)
CONTROL = re.compile(r"(stop|pause|resume|continue|show|open) (?:my |the )?photo (?:scan|review|check)")
ALL = re.compile(r"(?:select |tick |remove )?(?:all (?:of )?)?(?:the )?(?:doubles|duplicates)( but not (?:the )?blurry ones)?")
KEEP_ONE = re.compile(r"keep (?:the )?(first|second|third|fourth|[1-4])(?: one| photo)?")
ORDINALS = ("first", "second", "third", "fourth")
PAGE = 4
HERE = "Ask me on this computer, with screen sharing and the phone remote off."
FAILED = "I couldn't check that folder. I only look in local folders outside the Mac Photos library."
DID = "put reviewed photos in the bin"


def request(text):
    return FIND.fullmatch(plain(text))


def _preview(p):
    from PIL import Image, ImageOps

    try:
        if photo_scan.folder(p.path.parent) != p.parent:
            return ""
        raw = screenshot_reader.pixels(p.path, p.mark)
        with Image.open(io.BytesIO(raw)) as image:
            image.draft("RGB", (480, 480))
            image.thumbnail((480, 480))
            stream = io.BytesIO()
            ImageOps.exif_transpose(image).convert("RGB").save(stream, "JPEG", quality=85)
            return base64.b64encode(stream.getvalue()).decode("ascii")
    except Exception:
        return ""


def _size(n):
    return size(n) if n < 1024**3 else f"{n / 1024**3:.2f} GB"


def _synced(files):
    try:
        places = backup_places.all_places()
    except Exception:
        return True  # err on the side of a warning
    return any(backup_places.cloud_of(p.path, places) or re.search(
        r"one ?drive|i ?cloud|mobile documents|cloudstorage|google ?(?:drive|photos)|dropbox|my drive", str(p.path), re.I)
        for p, _ in files)


class Stopped(Exception):
    pass


class DoublePhotos:
    def __init__(self, brain):
        self.brain = brain
        self.enabled = (brain.cfg.raw.get("double_photos") or {}).get("enabled", True)
        self.directory = version_fs.workspace(brain.cfg) / photo_scan.CACHE
        self.jobs = Downloads(brain)  # the same deferred completion, file refresh and undo handling
        self.jobs.called = "your photos"
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.scanning = threading.Lock()
        self.thread = self.last = self.review = None
        self.checked = 0
        self.token = ""
        self.pictures = photo_finder.pictures_folder
        if brain.deeds.path and self.directory.exists():
            try:
                deeds = brain.deeds
                known = {d.tag for d in deeds.items}
                for ticket, at, _ in outstanding(photo_scan.database(self.directory), (deeds.now() - KEEP).isoformat()):
                    if ticket not in known:
                        deeds.items.append(Deed(at, DID, ticket, {"do": "double_photos", "ticket": ticket}, tag=ticket))
                deeds.items.sort(key=lambda d: d.at)
            except (OSError, version_fs.Unsafe):
                pass

    def _here(self):
        b = self.brain
        return (b.photo_finder._here() and not (b.remote and b.remote.at_it())
                and not (b.guard and b.guard.guarding))

    def _visible(self):
        stage = self.brain.stage
        return bool(self.review and stage and "card" in stage.open and (stage.card or {}).get("review") == self.token)

    def _clear(self):
        self.review, self.token = None, ""
        if self.brain.stage:
            self.brain.stage.forget_card(CARD)

    def _show(self):
        # The stage, any history of cards and the phone get no image or file information.
        self.token = uuid.uuid4().hex
        self.brain.stage.put_up("Review your photos", unkept("Local photo comparison"), kind=CARD,
                                key=CARD, review=self.token, private=True, local_photos=True)

    def _place(self, name):
        if not name or re.fullmatch(r"(?:the |my )?pictures(?: folder)?", name, re.I):
            return self.pictures()
        if Path(name).is_absolute():
            version_fs.local(Path(name))
            return Path(name)
        if not re.fullmatch(r"[\w .()'-]+", name):
            raise OSError
        # A named album in Pictures also works when file moving is off.
        album = re.sub(r"^(?:my |the )| folder$", "", name, flags=re.I)
        root = self.pictures()
        try:
            photo_scan.folder(root)
            matches = [p for p in root.iterdir() if p.name.casefold() == album.casefold()]
            if len(matches) == 1:
                return matches[0]
        except FileNotFoundError:
            pass
        if self.brain.file_moves:
            return self.brain.file_moves._place(name)
        raise OSError

    def handle(self, text):
        find, t = request(text), plain(text).casefold()
        control = CONTROL.fullmatch(t)
        selecting = self._visible() and (ALL.fullmatch(t) or KEEP_ONE.fullmatch(t) or t in (
            "leave these", "leave this set", "next set", "previous set", "review selected photos"))
        if not (find or control or selecting):
            return None
        b = self.brain
        if b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self._here():
            return HERE
        if not self.enabled or not b.files or not b.actions or not b.stage:
            return "I need photo review, file access and my display switched on."
        with self.lock:
            b.actions.moved_on()
            b.actions.trace = []
            b.files.moved_on()
            if self.jobs.busy:
                return "I'm still working on the photos you selected."
            if control and control[1] in ("pause", "stop"):
                self.stop.set()
                return f"I've stopped the photo scan after {self.checked:,}. Say “resume the photo scan” to carry on."
            if self.thread and self.thread.is_alive():
                if not self.stop.is_set():
                    return f"I've checked {self.checked:,} photos so far."
                return "I'm finishing the current file. Try resuming in a moment."
            if find:
                try:
                    root = self._place(find[2])
                    photo_scan.folder(root)
                except (ActionError, OSError, ValueError, version_fs.Unsafe):
                    return FAILED
                return self.start(root, find[1].casefold())
            if control and control[1] in ("resume", "continue"):
                return self.start(*self.last) if self.last else "Name the folder again. I'll reuse the photos I've already checked."
            if not self.review:
                return "Ask me to find your double and blurry photos first."
            if control:
                self._show()
                return "Your review is back on my display."
            r = self.review
            if m := ALL.fullmatch(t):
                r.doubles(bool(m[1]))
            elif m := KEEP_ONE.fullmatch(t):
                pos = int(m[1]) - 1 if m[1].isdigit() else ORDINALS.index(m[1])
                if pos >= len(self._page()):
                    return "There isn't a photo with that number on this page."
                r.keep([self._page()[pos]])
                for p in r.groups[r.at].photos:
                    r.tick(p, True)
            elif t != "review selected photos":
                self._turn("previous" if t == "previous set" else "next" if t == "next set" else "leave")
                return f"Set {r.at + 1} of {len(r.groups)}. {len(r.selected)} selected."
            self._show()
            return self._ask()

    def start(self, root, kind):
        self._clear()
        self.last, self.checked = (root, kind), 0
        self.stop = stop = threading.Event()

        def wait():
            if stop.is_set():
                raise Stopped

        def progress(n):
            self.checked = n

        def work():
            groups = None
            try:
                screenshot_reader.background()
                with self.scanning:
                    wait()
                    groups = photo_scan.scan(root, self.directory, wait, progress)
            except Stopped:
                return
            except Exception:
                pass  # no exception containing a filename in the log
            ready = self.jobs.ready or (lambda finish: finish())
            ready(lambda: self._finish(stop, groups, kind))

        self.thread = threading.Thread(target=work, daemon=True, name="Local photo scan")
        self.thread.start()
        return ("I'm checking photos on this computer, outside the Mac Photos library. "
                "I'll skip online-only files. Say “stop the photo scan” to pause.")

    def _finish(self, stop, groups, kind):
        with self.lock:
            if stop is not self.stop or stop.is_set():
                return ""
            if groups is None:
                return FAILED
            doubles = any(w in kind for w in ("double", "duplicate", "similar"))
            issues = any(w in kind for w in ("blurry", "blurred", "black"))
            review = photo_bin.Review(groups, doubles=doubles, issues=issues)
            if not review.groups:
                return f"I checked {self.checked:,} photos and found no matches."
            self.review = review
            if not self._here():
                return ""
            self._show()
            return (f"I found {number(sum(bool(g.best) for g in review.groups), 'set')} of doubles and "
                    f"{sum(not g.best for g in review.groups):,} possibly blurry or black photos. "
                    "Tick what should go, or say “all of the doubles but not the blurry ones”.")

    def _page(self):
        r = self.review
        return r.groups[r.at].photos[r.offset:r.offset + PAGE]

    def _turn(self, how):
        r = self.review
        group = r.groups[r.at]
        if how == "leave":
            r.keep(group.photos)
        if how in ("more", "back"):
            offset = r.offset + (PAGE if how == "more" else -PAGE)
            if 0 <= offset < len(group.photos):
                r.offset = offset
        else:
            r.at = min(len(r.groups) - 1, max(0, r.at + (-1 if how == "previous" else 1)))
            r.offset = 0
        self._show()

    def page(self, token):
        with self.lock:
            if not self._visible() or token != self.token or not self._here():
                return None
            r = self.review
            group = r.groups[r.at]
            items = []
            for p in self._page():
                f = p.info
                # Only the loopback page sees these strings. Never use a name as a command.
                name = unkept(downloads_card._clean(str(p.path)))
                items.append(dict(name=shown(name), day=f.day, place=f.place, size=_size(p.mark.size),
                                  dimensions=f"{f.width} × {f.height}", problem=f.problem, best=p is group.best,
                                  kept=r.kept(p), selected=photo_bin.identity(p) in r.selected, data=_preview(p)))
            if self._here() and self._visible():
                return dict(at=r.at, total=len(r.groups), label=group.label, offset=r.offset, count=len(group.photos),
                            items=items, selected=len(r.selected))

    def choose(self, sent):
        with self.lock:
            if not self._visible() or sent.get("key") != self.token or not self._here():
                return False
            how, n = sent.get("do"), sent.get("n")
            if how in ("next", "previous", "leave", "more", "back"):
                self._turn(how)
            elif how in ("tick", "untick") and type(n) is int and 0 <= n < len(self._page()):
                self.review.tick(self._page()[n], how == "tick")
                self._show()
            else:
                return False
            return True

    def _ask(self):
        r, token = self.review, self.token
        files = r.approved()
        if not files:
            return "Nothing is selected. I always keep the best of each set."
        amount = _size(sum(p.mark.size for p, _ in files))
        warning = "These include synced photos. Deleting them here deletes them everywhere. " if _synced(files) else ""
        question = (f"{warning}That frees up to {amount} when the bin is emptied. "
                    f"Put {number(len(files), 'photo')} in the {self.jobs.bin}?")

        def confirmed():
            with self.lock:
                if not self._here():
                    return HERE
                if not self._visible() or token != self.token or self.review is not r or r.approved() != files:
                    return "The review changed. I've left the photos alone."
                self._clear()
                return self._recycle(r, files)

        def adjust(text):
            if confirm_reply(text, asked=question) == "yes" and not re.fullmatch(r"yes(?: please)?|yep|yeah", text.strip(" .!?"), re.I):
                return "Only a plain yes will do. " + question

        hands = self.brain.actions
        hands._ask(question, confirmed, themselves=True)
        hands.bind_message()
        hands.pending.adjust = adjust
        return question

    def _recycle(self, review, files):
        deeds = self.brain.deeds
        at, group, ticket = deeds.now(), deeds.group, uuid.uuid4().hex

        def finished(result, current, later):
            if result.done:
                self.jobs._refresh()
                deeds.did(DID, {"do": "double_photos", "ticket": ticket}, tag=ticket, group=group)
            said = f"I put {number(len(result.done), 'photo')} in the {self.jobs.bin}."
            if result.left:
                said += f" I couldn't safely move {len(result.left)}."
            return (said + " " + result.trouble).strip()

        return self.jobs._work(lambda: photo_bin.recycle(self.directory, ticket, at, review, files), finished,
                               "I'm checking the photos again.", "I stopped because I couldn't safely record the moves.")

    def undo(self, how):
        if not self._here():
            raise ActionError(HERE)
        ticket = how["ticket"]

        def finished(result, current, later):
            if result.done:
                self.jobs._refresh()
            said = f"I put {number(len(result.done), 'photo')} back."
            if result.left:
                said += f" I couldn't safely restore {len(result.left)}. Check the bin and the original names."
                if not later:
                    raise ActionError(said)
            elif later:
                self.brain.deeds.taken_back(ticket)
                self.brain.deeds._save()
            return said

        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ActionError("Stop the photo scan before undoing that.")
            return self.jobs._work(lambda: photo_bin.restore(self.directory, ticket), finished, "I'm putting those photos back.",
                                   "I couldn't safely restore those photos.", undo=True)

    def close(self):
        self.stop.set()

    def forget_undo(self, tickets):
        if self.directory.exists():
            with closing(sqlite3.connect(photo_scan.database(self.directory))) as db, db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='tidy'").fetchone():
                    db.executemany("DELETE FROM tidy WHERE ticket=?", ((t,) for t in tickets))

    def forget(self):
        with self.lock:
            self.close()
            if self.jobs.busy:
                raise OSError("Wait for the photo job to stop.")
            self._clear()
            self.last = None
            with self.scanning:
                if self.directory.exists():
                    path = photo_scan.database(self.directory)
                    for tail in ("", "-journal", "-wal", "-shm"):
                        Path(str(path) + tail).unlink(missing_ok=True)
                    self.directory.rmdir()
