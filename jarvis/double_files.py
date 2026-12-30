"""“What do I have twice?” Local review. The window can tick rows, never name a file or approve a move."""
from __future__ import annotations

from pathlib import Path
import re
import threading
import uuid

from .request_words import after_preface
from . import copy_bin, copy_scan, downloads_fs as fs, downloads_plan, files, photo_scan, version_fs
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .conversation import shown, unkept
from .deeds import Deed, KEEP
from .downloads import Downloads
from .downloads_card import _clean, number
from .downloads_log import Journal, forget_undo, outstanding
from .given_files import shared_file
from .in_front import FOLDERS
from .version_diff import size

FIND = re.compile(r"(?:what(?: files)? (?:do i have|have i got) twice|which files do i have twice|(?:find|show me|list) (?:the )?files i(?: have|'ve got) twice|"
                  r"(?:find|show me|check for|look for|list) (?:my |the |any )?(?:exact (?:copies|duplicates)|(?:double|duplicate|identical) files))"
                  r"(?: (?:(?:in|on|under|across|between|from) (.+)|(?P<here>here)))?", re.I)
OPEN = re.compile(r"here|this folder|the (?:open|current) folder|the folder (?:i have open|that's open|that is open|i'm in)", re.I)
CHOSEN = re.compile(r"(?:these|those|(?:the |my )?(?:selected|chosen|highlighted)) (?:two |2 )?folders", re.I)
TICK = re.compile(r"(select|tick|untick|unselect) (?:copy|file) (one|two|three|four|five|six|[1-6])")
CONTROLS = {"next file set": "next", "previous file set": "previous", "more copies": "more", "earlier copies": "back",
            "select extra copies": "extras", "review selected files": "review", "show the file review": "show",
            "stop the file scan": "stop"}
CARD, PAGE = "file-review", 6
DID = "put reviewed duplicate files in the bin"
HERE = "Ask me on this unlocked computer with screen sharing and the phone remote off."
FAILED = "I couldn't check that folder safely. Open a local folder or select the folders to compare."


def request(text):
    return FIND.fullmatch(plain(after_preface(text)))


def usual():
    # Redirected Windows folders need not have their English name, even on disk.
    if files.IS_WINDOWS:
        from win32com.shell import shell

        return {"downloads": fs.downloads(), **{
            key.lower(): Path(shell.SHGetKnownFolderPath(getattr(shell, "FOLDERID_" + key), 0, None))
            for key in ("Desktop", "Documents", "Pictures")}}
    places = {p.name.casefold(): p for p in files.usual_folders()}
    return {"downloads": fs.downloads(), **{k: places[k] for k in ("desktop", "documents", "pictures") if k in places}}


def _named(name, places, scope, cfg, check):
    name = name.strip().strip('"')
    if Path(name).is_absolute():
        return Path(name)
    bare = re.sub(r"^(?:my |the )?(?:folder (?:called|named) )?| folder$", "", name, flags=re.I).strip()
    if not bare or Path(bare).name != bare or bare in (".", ".."):
        raise OSError
    key = downloads_plan._key(bare)
    if key in places:
        return places[key]
    roots = [*places.values(), *(cfg.path(s) for s in (cfg.raw.get("files") or {}).get("folders", []))]
    matches = list(copy_scan.walk(roots, scope, copy_scan.Scan(), check, named=key))
    if len(matches) != 1:
        raise OSError
    return matches[0]


def _size(n):
    return size(n) if n < 1024**3 else f"{n / 1024**3:.2f} GB"


class DoubleFiles:
    def __init__(self, brain):
        self.brain = brain
        self.jobs = Downloads(brain)
        self.jobs.called = "your duplicate files"
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.usual = usual
        self.groups = ()
        self.selected = set()
        self.token = ""
        self.at = self.offset = 0
        self.directory = version_fs.workspace(brain.cfg) / ".jarvis_double_files"
        deeds = brain.deeds
        if deeds.path and self.directory.exists():
            try:
                known = {d.tag for d in deeds.items}
                for ticket, at, _ in outstanding(self._database(), (deeds.now() - KEEP).isoformat()):
                    if ticket not in known:
                        deeds.items.append(Deed(at, DID, ticket, {"do": "double_files", "ticket": ticket}, tag=ticket))
                deeds.items.sort(key=lambda d: d.at)
            except copy_scan.ERRORS:
                pass

    @property
    def enabled(self):
        return (self.brain.cfg.raw.get("double_files") or {}).get("enabled", True)

    def _database(self):
        return photo_scan.database(self.directory)  # same guarded SQLite layout, a separate private directory

    def _here(self):
        b = self.brain
        return (b.at_unlocked_computer() and not shared_file.get() and not b.screenshots.covered()
                and not (b.remote and b.remote.at_it()) and not (b.guard and b.guard.guarding))

    def _visible(self):
        stage = self.brain.stage
        return bool(self.enabled and self.brain.files and self.groups and stage and "card" in stage.open and (stage.card or {}).get("review") == self.token)

    def _clear(self):
        self.groups, self.token = (), ""
        self.at = self.offset = 0
        self.selected.clear()
        if self.brain.stage:
            self.brain.stage.forget_card(CARD)

    def _show(self):
        self.token = uuid.uuid4().hex
        self.brain.stage.put_up("Exact file copies", unkept("Local file comparison"), kind=CARD,
                                key=CARD, review=self.token, private=True)

    def handle(self, text):
        words = plain(text)
        find, t = request(text), words.casefold()
        how, tick = CONTROLS.get(t), TICK.fullmatch(t)
        if not find and how not in ("stop", "show") and not ((tick or how) and self._visible()):
            return None
        b = self.brain
        if b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self.enabled or not (b.files and b.actions and b.stage):
            return "I need duplicate file review, file access and my display switched on."
        if shown(text) != text or not self._here():
            return HERE
        with self.lock:
            b.actions.moved_on()
            b.actions.trace = []
            b.files.moved_on()
            if how == "stop":
                self.stop.set()
                return "I've stopped looking for duplicate files."
            if self.jobs.busy:
                return "I'm still working on your duplicate files."
            if find:
                self._clear()
                return self._start(find[1] or find["here"] or "")
            if not self.groups:
                return "Ask me to find duplicate files first."
            if how == "review":
                return self._ask()
            if tick:
                n = int(tick[2]) if tick[2].isdigit() else "one two three four five six".split().index(tick[2]) + 1
                if not self._choose("tick" if tick[1] in ("select", "tick") else "untick", n - 1):
                    return "Choose a file on this page and leave at least one copy unticked."
            elif how == "extras":
                self.selected = {f for g in self.groups for f in g[1:]}
                self._show()
            elif how == "show":
                self._show()
            else:
                self._choose(how)
            return f"Set {self.at + 1} of {len(self.groups)}. {len(self.selected)} selected."

    def _front(self, name):
        front = self.brain.file_jobs and self.brain.file_jobs.in_front
        if front and OPEN.fullmatch(name):
            return [Path(front.folder())]
        if front and CHOSEN.fullmatch(name):
            w = front._window()
            if w and w.exe.lower() in FOLDERS:
                kind, paths = front.look(sending=True)  # reject Finder aliases before conversion
                if kind == "files":
                    return [Path(p) for p in paths]
        raise OSError

    def _start(self, name):
        try:
            front = self._front(name) if OPEN.fullmatch(name) or CHOSEN.fullmatch(name) else None
        except (OSError, ActionError):
            return FAILED
        self.stop = stop = threading.Event()

        def check():
            if stop.is_set():
                raise Interrupted

        def search():
            scope, places = copy_scan.Scope(self.brain.cfg), self.usual()
            roots = front
            if roots is None:
                roots = ([_named(p, places, scope, self.brain.cfg, check) for p in re.split(r",\s*(?:and )?| and ", name, flags=re.I)]
                         if name else list(places.values()))
            if name:
                for p in roots:
                    scope.folder(p)  # no silent fallback to other folders on an ambiguous or unsafe request
            return copy_scan.scan(roots, places["downloads"], scope, check)

        def work():
            try:
                return search()
            except Interrupted:
                return copy_scan.Scan()

        def finish(result, current, later):
            with self.lock:
                if stop.is_set() or not self.enabled or not self._here():
                    return ""
                if not result.folders:
                    return FAILED
                self.groups = result.groups
                tail = f" I left {number(result.cloud, 'cloud-only file')} alone." if result.cloud else ""
                if result.skipped:
                    tail += " I skipped protected or unavailable items."
                if not self.groups:
                    return "I found no exact copies in the folders I could check." + tail
                count = sum(len(g) - 1 for g in self.groups)
                amount = _size(sum((len(g) - 1) * g[0].mark.size for g in self.groups))
                if current:
                    self._show()
                next_step = "Tick the copies to move, then review selected files." if current else "Say “show the file review”."
                return f"I found {number(count, 'extra copy', 'extra copies')} taking up {amount}.{tail} {next_step}"

        return self.jobs._work(work, finish, "I'm comparing whole files. Say “stop the file scan” to stop.", FAILED)

    def _page(self):
        return self.groups[self.at][self.offset:self.offset + PAGE]

    def page(self, key):
        with self.lock:
            if not self._visible() or key != self.token or not self._here():
                return None
            group = self.groups[self.at]
            last = sum(f not in self.selected for f in group) == 1
            items = [dict(last=last and f not in self.selected, path=shown(unkept(_clean(str(f.path)))), suggested=f is group[0], selected=f in self.selected)
                     for f in self._page()]
            return dict(items=items, at=self.at, total=len(self.groups), offset=self.offset, count=len(group),
                        size=_size(group[0].mark.size), why=copy_scan.reason(group), selected=len(self.selected),
                        amount=_size(sum(f.mark.size for f in self.selected)))

    def choose(self, sent):
        with self.lock:
            return bool(self._visible() and sent.get("key") == self.token and self._here()
                        and self._choose(sent.get("do"), sent.get("n")))

    def _choose(self, how, n=None):
        group = self.groups[self.at]
        if how in ("next", "previous"):
            self.at = min(len(self.groups) - 1, max(0, self.at + (1 if how == "next" else -1)))
            self.offset = 0
        elif how in ("more", "back"):
            offset = self.offset + (PAGE if how == "more" else -PAGE)
            if 0 <= offset < len(group):
                self.offset = offset
        elif how in ("tick", "untick") and type(n) is int and 0 <= n < len(self._page()):
            f = self._page()[n]
            if how == "tick":
                if not any(other != f and other not in self.selected for other in group):
                    return False
                self.selected.add(f)
            else:
                self.selected.discard(f)
        else:
            return False
        self._show()
        return True

    def _ask(self):
        pairs, token = copy_bin.approved(self.groups, self.selected), self.token
        if not pairs:
            return "Tick the files to move, leaving at least one of each."
        amount = _size(sum(f.mark.size for f, _ in pairs))
        question = (f"That frees up to {amount} once the bin is emptied. "
                    f"Put {number(len(pairs), 'selected file')} in the {self.jobs.bin}?")

        def confirmed():
            with self.lock:
                if not self._here():
                    return HERE
                if not self._visible() or self.token != token or pairs != copy_bin.approved(self.groups, self.selected):
                    return "The review changed. I've left the files alone."
                self._clear()
                return self._move(pairs)

        def adjust(text):
            if confirm_reply(text, asked=question) == "yes" and not re.fullmatch(r"yes(?: please)?", text.strip(" .!?"), re.I):
                return "I need a plain yes. " + question

        hands = self.brain.actions
        hands._ask(question, confirmed, themselves=True)
        hands.bind_message()
        hands.pending.adjust = adjust
        return question

    def _move(self, pairs):
        deeds, ticket = self.brain.deeds, uuid.uuid4().hex
        at, group = deeds.now(), deeds.group

        def work():
            return copy_bin.recycle(Journal(self._database(), ticket), at, pairs, copy_scan.Scope(self.brain.cfg), self._here)

        def finish(result, current, later):
            if result.done:
                deeds.did(DID, {"do": "double_files", "ticket": ticket}, tag=ticket, group=group)
                self.jobs._refresh()
            said = f"I put {number(len(result.done), 'file')} in the {self.jobs.bin}."
            if result.left:
                said += f" I couldn't safely move {len(result.left)}."
            return (said + " " + result.trouble).strip()

        return self.jobs._work(work, finish, "I'm comparing those files again.", "I couldn't safely record the moves, so I stopped.")

    def undo(self, how):
        if not self._here():
            raise ActionError(HERE)
        ticket = how["ticket"]

        def work():
            return copy_bin.restore(Journal(self._database(), ticket), copy_scan.Scope(self.brain.cfg))

        def finish(result, current, later):
            if result.done:
                self.jobs._refresh()
            said = f"I put {number(len(result.done), 'file')} back."
            if result.left:
                said += f" I couldn't safely restore {len(result.left)}. Check the bin and the original names."
                if not later:
                    raise ActionError(said)
            elif later:
                self.brain.deeds.taken_back(ticket)
                self.brain.deeds._save()
            return said

        with self.lock:
            return self.jobs._work(work, finish, "I'm restoring those files.", "I couldn't safely restore those files.", undo=True)

    def forget_undo(self, tickets):
        if self.directory.exists():
            forget_undo(self._database(), tickets)

    def forget(self):
        with self.lock:
            if self.jobs.busy:
                raise OSError("Wait for the file job to stop.")
            self._clear()
            if self.directory.exists():
                path = self._database()
                for suffix in ("", "-journal", "-wal", "-shm"):
                    Path(str(path) + suffix).unlink(missing_ok=True)
                self.directory.rmdir()
                deeds = self.brain.deeds
                for item in deeds.items:
                    if item.tag and (item.how or {}).get("do") == "double_files":
                        deeds.let_go(item.tag, "you asked me to forget the undo record")
                deeds._save()

    def close(self):
        self.stop.set()


class Interrupted(Exception):
    pass
