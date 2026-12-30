"""A local folder comparison. Only a second request and a fresh, local yes can make copies."""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata

from . import arabic_names, folder_diff, folder_pair, version_fs
from .actions.pc import ActionError
from .actions.runner import plain
from .actions.yes_no import confirm_reply
from .conversation import shown, unkept
from .file_jobs import MOST, _big
from .files import ANSWER_SECONDS
from .other_computer import _free

KEY = "compare_folders"
HERE = "Ask me on this computer with it unlocked and your screen private."
PAGE = 12
_STOP = re.compile(r"(?:stop|cancel) (?:the |this )?(?:folder comparison|comparing(?: (?:them|(?:the |those |these )?folders))?|comparison|copying(?: the files)?)")
_STATUS = re.compile(r"(?:how far (?:along )?are you|how(?:'s| is) (?:the )?(?:folder comparison|comparison|copy) going|folder comparison progress)")
_COPY = re.compile(r"copy (?:over )?(?:just )?(?:(?:the )?(missing|newer)(?: ones| copies| files)?|what(?:'s| is) (missing|newer))(?: (?:to |onto )?(.+))?")
_AGREE = re.compile(r"yes(?: please| go ahead| do it)?|yep|yeah|sure|ok(?:ay)?|go ahead|please do|do it", re.I)


def _rows(diff, page):
    """Only one page at a time travels to the display. Names are literal data, never Markdown."""
    def part(items):
        return items[page * PAGE:(page + 1) * PAGE]

    def column(label, items, render=str):
        return [label, len(items), [render(i) for i in part(items)]]

    def side(i):
        tree = diff.trees[i]
        name = lambda key: tree.name(tree.files[key].path)
        where = "there" if i else "here"
        return [
            column("Only " + where, diff.only[i], name),
            column("Newer " + where, diff.newer[i], name),
            column("Same content, different name", diff.renamed, lambda pair: name(pair[i])),
            column("Different content, dates tied", diff.uncertain, name),
            column("Only in the cloud", tree.cloud),
            column("Couldn't compare or skipped", tree.skipped),
        ]

    return [row for n, row in enumerate(zip(side(0), side(1))) if n < 2 or any(c[1] for c in row)]


def _summary(diff):
    only, newer = [len(x) for x in diff.only], [len(x) for x in diff.newer]
    extra = [(len(diff.renamed), "under different names"), (len(diff.uncertain), "different with tied dates"),
             (sum(len(t.cloud) for t in diff.trees), "only in the cloud"), (sum(len(t.skipped) for t in diff.trees), "skipped")]
    counts = [f"{only[0]:,} only here", f"{only[1]:,} only there", f"{newer[0]:,} newer here", f"{newer[1]:,} newer there"]
    counts.extend(f"{count:,} {label}" for count, label in extra if count)
    return "I found " + ", ".join(counts) + f", and {diff.same:,} the same."


def _literal(path):
    # No newlines or bidi overrides from a filename can add or reverse a line of the plan.
    return "".join(ascii(c)[1:-1] if unicodedata.category(c).startswith("C") else c for c in str(path))


def _offer(diff):
    choices = []
    newer = [len(diff.newer[i]) - len(diff.already[i]) for i in (0, 1)]
    for group, label in ((diff.only, "missing"), (newer, "newer")):
        if any(group):
            direction = " there" if group[0] else " here"
            choices.append(f"“copy the {label} ones{direction}”")
    return " Say " + " or ".join(choices) + " for a copy plan." if choices else ""


class Progress:
    def __init__(self, owner, copying=0):
        self.owner, self.copying = owner, copying
        self.cancel = threading.Event()
        self.found = self.copied = self.read = self.block = 0
        self.total = None
        self.next = time.monotonic() + 30

    def say(self):
        if self.copying:
            return f"I've copied {self.copied:,} of {self.copying:,} files."
        if self.total is None:
            return f"I've found {self.found:,} items so far."
        if not self.total:
            return f"I'm comparing {self.found:,} items."
        return f"I've read {_big(min(self.read + max(self.block, 0), self.total))} of {_big(self.total)} across {self.found:,} items."

    def __call__(self, step="", size=0):
        if self.cancel.is_set() or (self.copying and not self.owner._here()):
            raise version_fs.Paused
        if step == "found":
            self.found += 1
        elif step == "total":
            self.total = size
        elif step == "checking":
            self.block, self.size = -version_fs.CHUNK, size  # digest checks once before opening, then after each block
        elif step == "reading":
            self.block = min(self.size, self.block + version_fs.CHUNK)
        elif step == "read":
            self.block, self.read = 0, self.read + size
        elif step == "copied":
            self.copied += 1
        if self.owner.ready and time.monotonic() >= self.next:
            self.next = time.monotonic() + 30
            self.owner.ready(lambda: self.say() if self.owner.running is self and self.owner._here()
                             and not self.owner.brain.actions.awaiting() and not self.cancel.is_set() else "")


class CompareFolders:
    def __init__(self, brain):
        self.brain = brain
        self.enabled = (brain.cfg.raw.get(KEY) or {}).get("enabled", True)
        self.drives = folder_pair.drives
        self.running = self.result = self.ready = None
        self.until = self.page = self.pages = self.turn = 0

    def _here(self):
        b = self.brain
        return b.at_unlocked_computer() and not b.screenshots.covered() and not (b.remote and b.remote.at_it())

    def forget(self):
        if self.running:
            self.running.cancel.set()
            self.running = None
        self.result = None
        if self.brain.stage:
            self.brain.stage.forget_card(KEY)

    def handle(self, text):
        b = self.brain
        if shown(text) != text:
            return None
        if self.result and (time.monotonic() >= self.until or self.turn + 1 < b.deeds.turn):
            self.result = None  # don't keep a large tree once it can no longer answer a follow-up
        names = folder_pair.request(text, b.files)
        if not (names or self.running or self.result):
            return None
        t = plain(text).casefold()
        stop = self.running and _STOP.fullmatch(t)
        progress = self.running and _STATUS.fullmatch(t)
        copy = self.result and _COPY.fullmatch(t)
        page = self.result and re.fullmatch(r"(next|previous) (?:page of (?:folder )?differences|folder page)", t)
        if not (names or copy or stop or progress or page):
            return None
        if b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        if not self.enabled or not b.files or not b.file_jobs or not b.actions:
            return "Folder comparison or file access is switched off."
        if not self._here():
            return HERE
        b.actions.moved_on()
        b.actions.trace = []
        b.files.moved_on()
        if stop:
            self.running.cancel.set()
            if self.running.copying:
                return "I'm stopping the copy. I'll tell you how many finished."
            self.forget()
            return "I've stopped comparing the folders."
        if self.running:
            return self.running.say()
        if names:
            self.forget()

            def scan(tick):
                paths = folder_pair.find(b, names, self.drives)
                return folder_diff.compare(*paths, tick)

            return self._work(scan)
        if page:
            self.page = min(self.pages - 1, max(0, self.page + (1 if page[1] == "next" else -1)))
            self._show()
            return f"Page {self.page + 1} of {self.pages}."
        return self._ask(copy[1] or copy[2], copy[3])

    def _show(self):
        b, diff = self.brain, self.result
        self.turn, self.until = b.deeds.turn, time.monotonic() + ANSWER_SECONDS
        rows = _rows(diff, self.page)
        self.pages = max(1, max((cell[1] + PAGE - 1) // PAGE for row in rows for cell in row))
        body = dict(paths=[str(t.root) for t in diff.trees], rows=rows, same=diff.same, page=self.page + 1, pages=self.pages)
        if b.stage:
            b.stage.put_up("Folder comparison", unkept(json.dumps(body)), kind=KEY, key=KEY, private=True)

    def _work(self, job, copying=0):
        """Small trees finish in this turn. The voice loop stays free to report progress or stop a long read."""
        done, release = threading.Event(), threading.Event()
        work = self.running = Progress(self, copying)
        b = self.brain
        answer = "I couldn't read both folders. Check that they're local, separate and still connected."

        def finish():
            if self.running is not work:
                return ""
            self.running = None
            if not self._here() or (b.actions.awaiting() and not b.actions.pending.parked):
                return ""
            if isinstance(answer, str):
                return answer
            self.result, self.page = answer, 0
            self._show()
            return _summary(answer) + (_offer(answer) if b.stage and b.file_moves else "")

        def run():
            nonlocal answer
            try:
                answer = job(work)
            except ActionError as e:
                answer = unkept(str(e))
            except Exception:
                # Neither a private path nor the OS error is suitable for a log or a planner.
                if copying:
                    answer = "I couldn't finish the copies. Please check the destination folder."
            finally:
                done.set()
            release.wait()
            if later and self.running is work:
                self.ready(finish)

        threading.Thread(target=run, name="Folder copies" if copying else "Folder comparison", daemon=True).start()
        later = not done.wait(.15 if self.ready else None)
        release.set()
        if not later:
            return finish()
        return ("I'm copying the files. Say “stop copying” to stop." if copying else
                "I'm comparing the folders. Say “how far are you” or “stop comparing”.")

    def _ask(self, which, direction):
        b, diff = self.brain, self.result
        moves = b.file_moves
        if not moves or not moves.deeds or not b.stage:
            return "I need file moves, undo and my display on to show the copy plan."
        # By default the first folder supplies the second. Never silently copy both ways.
        if direction in (None, "there", "the second folder", "the other folder"):
            i = 0
        elif direction in ("here", "the first folder", "this folder"):
            i = 1
        else:
            try:
                disk = folder_pair._disk(direction, self.drives)
            except ActionError:
                return "I can't match that drive with the folders I compared."
            matches = [j for j, tree in enumerate(diff.trees) if
                       (tree.root.is_relative_to(disk) if disk else arabic_names.key(tree.root.name.casefold()) == arabic_names.key(direction))]
            if len(matches) != 1:
                return "Say “copy the " + which + " ones here” or “copy the " + which + " ones there”."
            i = 1 - matches[0]
        paths = diff.only[i] if which == "missing" else [key for key in diff.newer[i] if key not in diff.already[i]]
        if not paths:
            return "There aren't any of those to copy in that direction."
        if len(paths) > MOST * 10:
            return f"That's more than {MOST * 10:,} files. Compare smaller subfolders to copy them."
        source, target = diff.trees[i], diff.trees[1 - i]
        plan = []
        try:
            target.check(target.root)
            for name in paths:
                file = source.files[name]
                old = target.files.get(name)
                dest = target.destination(source, file)
                if old:
                    target.check(old.path.parent)
                    dest = _free(old.path.parent, f"{old.path.stem} (newer){old.path.suffix}")
                plan.append((file, dest, old))
        except (OSError, version_fs.Unsafe):
            return "That folder changed. Compare the folders again."
        lines = [f"From  {_literal(source.root)}", f"To  {_literal(target.root)}", "", "New copies only. Every existing file stays in place.", ""]
        lines.extend(f"{_literal(source.name(f.path))}  →  {_literal(target.name(dest))}" for f, dest, _ in plan)
        b.stage.put_up("Review copies", unkept("\n".join(lines)), kind="sources", key=KEY, private=True)
        card = b.stage.card
        if not card or card.get("key") != KEY or card.get("kind") != "sources":
            return "I couldn't show the copy plan, so I'll leave those files alone."
        to = "here" if i else "there"
        count = len(plan)
        question = (f"Copy {count:,} {which} file{'s' if count != 1 else ''} {to} as shown? "
                    "I'll keep every existing file. A synced folder may upload the copies.")

        def yes():
            if not self._here():
                return HERE
            if (self.result is not diff or not self.enabled or b.file_moves is not moves or not b.files
                    or time.monotonic() >= self.until or not b.stage or not card or b.stage.card is not card):
                return "That plan is no longer current. Compare the folders again."
            self.forget()
            group = b.deeds.group
            return self._work(lambda tick: moves.copy_compared(source, target, plan, group, tick), count)

        def adjust(reply):
            if confirm_reply(reply, asked=question) == "yes" and not _AGREE.fullmatch(plain(reply)):
                return question

        runner = b.actions
        runner._ask(question, yes, about=KEY, themselves=True)
        runner.pending.adjust = adjust
        runner.bind_message()
        return question
