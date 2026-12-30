"""A private, short-lived review. The local card can change rectangles, never approve or save."""
from __future__ import annotations

import base64
import re
import secrets
import threading
import time
import weakref
from datetime import datetime
from pathlib import Path

from . import black_out_copy, given_files, screenshot_reader, version_fs
from .actions.runner import confirm_reply, tidy
from .black_out_pages import KINDS, LIMIT, open_pages, png, read_pixels
from .black_out_words import PRIVATE, Text, detected, key, quotes, request
from .conversation import unkept

HERE = "Please do that on this computer, with your screen private."
PICK = "Open or select one local PDF or picture, or give me its exact name."
FAILED = "I couldn't check a safe copy, so I haven't saved one. Your original is unchanged."
LOOK = "I may miss unreadable scans, handwriting or addresses written differently. Look it over before you send it."
WHY = {"locked": "That PDF is locked or encrypted.", "signed": "That PDF is signed or has a signature field.",
       "large": "That file is too large or has more than one picture.", "unreadable": "I couldn't read that file safely."}


LONG = "That's too long for me to read here in one go. Try it with fewer pages. Your original is unchanged."
READ_SECONDS = 90  # he hears nothing meanwhile, and saving reads it all once more


class TooLong(Exception):
    pass


class Review:
    def __init__(self, path, stamp, folder, want, rows):
        self.path, self.stamp, self.folder = path, stamp, folder
        self.kinds = want.kinds
        self.pages = [page for page, _ in rows]
        self.readings = []
        self.groups = []  # (word or "" for a hand-drawn rectangle, {page number: boxes})
        self.off = set()
        self.token = secrets.token_hex(16)
        self.revision, self.shown, self.ticket = 0, None, None
        self.lock = threading.Lock()
        self.unread = 0
        self.literals = want.words
        self.missing = 0  # how many of the words and kinds they named were nowhere to be found
        until = time.monotonic() + READ_SECONDS
        for page, letters in rows:
            if time.monotonic() > until:
                raise TooLong
            scan = read_pixels(page.image())
            if not scan.flat:
                self.unread += 1
            self.readings.append([Text(letters), scan])

    def find(self, ask, categories):
        readings = [layer.text for pair in self.readings for layer in pair if layer.flat]
        words = self.literals + [w for text in readings for w in detected(text, self.kinds)]
        if categories:
            words.extend(quotes(ask, categories, readings, self.literals))
        unique = {key(w): w for w in words if key(w)}
        if len(unique) > 3000:
            raise ValueError
        for flat, word in unique.items():
            places = {}
            for n, pair in enumerate(self.readings):
                forms = {flat}
                if re.search("[\u0600-\u06ff]", flat):
                    forms.add(flat[::-1])  # visual order in some PDF fonts
                boxes = sorted({box for layer in pair for form in forms for box in layer.places(form, self.pages[n].size)})
                if boxes:
                    places[n] = boxes
            if places:
                self.groups.append((word, places))
        found = {key(w) for w, _ in self.groups}
        self.missing = sum(flat not in found for flat in {key(w) for w in self.literals if key(w)}) + sum(not any(w for text in readings for w in detected(text, {kind})) for kind in self.kinds)
        self.readings.clear()

    def not_found(self):
        """Never the words themselves: they are private, and this is said aloud."""
        return "" if not self.missing else (" I couldn't find one of the things you named" if self.missing == 1 else f" I couldn't find {self.missing} of the things you named") + ", so look for it yourself."

    def boxes(self, n):
        return [(i, rect) for i, (_, places) in enumerate(self.groups) if i not in self.off for rect in places.get(n, ())]

    def change(self, sent):
        """No text or paths accepted. A change invalidates an earlier view, including one still loading."""
        n, action = sent.get("page"), sent.get("do")
        if type(n) is not int or not 0 <= n < len(self.pages):
            return {}
        page = self.pages[n]
        if action != "page" and sent.get("revision") != self.revision:
            return {}
        if action == "seen":
            if not self.ticket or self.ticket != (n, sent.get("ticket")):
                return {}
            self.shown = self.revision
            return {"ok": True}
        if action == "toggle":
            i = sent.get("group")
            if type(i) is not int or not 0 <= i < len(self.groups) or n not in self.groups[i][1]:
                return {}
            self.off.symmetric_difference_update({i})
        elif action == "add":
            rect = sent.get("box")
            if not isinstance(rect, list) or len(rect) != 4 or not all(type(i) is int for i in rect):
                return {}
            x, y, r, b = rect
            if not (0 <= x < r <= page.size[0] and 0 <= y < b <= page.size[1]) or len(self.groups) >= 4000:
                return {}
            self.groups.append(("", {n: [rect]}))
        elif action != "page":
            return {}
        if action != "page":
            self.revision += 1
        self.shown = None
        self.ticket = (n, secrets.token_hex(12))
        marks = [(i, rect, i not in self.off) for i, (_, places) in enumerate(self.groups) for rect in places.get(n, ())]
        marked = sorted({p for i, (_, places) in enumerate(self.groups) if i not in self.off for p in places})
        return {"ok": True, "marked": marked, "image": base64.b64encode(png(page.image())).decode("ascii"), "marks": marks,
                "revision": self.revision, "ticket": self.ticket[1], "count": len(self.groups)-len(self.off), "size": page.size}

    def save(self):
        if self.shown != self.revision:
            return "I couldn't confirm you saw the current preview. Please start again. Your original is unchanged."
        boxes = [[box for _, box in self.boxes(n)] for n in range(len(self.pages))]
        if not any(boxes):
            return "Nothing was marked. I made no copy. Your original is unchanged. " + LOOK
        kept = {key(self.groups[i][0]) for i in self.off}
        words = {w for w in self.literals if key(w) and key(w) not in kept}
        words.update(w for i, (w, _) in enumerate(self.groups) if w and i not in self.off)
        if version_fs.mark(self.path, inside=True) != self.stamp:
            return "The file changed since the preview. I made no copy."
        data = black_out_copy.checked(self.pages, boxes, words, self.kinds, kept)
        pdf = bool(self.pages[0].paper)
        target = black_out_copy.publish(self.path, self.stamp, self.folder, data, ".pdf" if pdf else ".png")
        loss = " The pages are pictures, so you can't copy text from them." if pdf else " I removed the picture's metadata."
        return f"I saved {target.name} beside your original. The original is unchanged. Nothing was sent.{loss}{self.not_found()} {LOOK}"


class BlackOut:
    def __init__(self, brain):
        self.brain = brain
        self.active = lambda: None

    @property
    def enabled(self):
        return (self.brain.cfg.raw.get("black_out") or {}).get("enabled", True)

    def _here(self):
        b = self.brain
        return bool(b.actions and b.stage and b.actions.last_moment.source in ("", "voice", "typed")
                    and b.screenshots._here() and not b.screenshots.covered() and not b.actions._locked()
                    and not getattr(b.guard, "guarding", False) and not (b.remote and b.remote.at_it())
                    and not getattr(getattr(b.stage, "bus", None), "showcase", False))

    def _source(self, source):
        jobs = self.brain.file_jobs
        if source == "this":
            which, paths = jobs.in_front.look() if jobs.in_front else ("", [])
            return Path(paths[0]) if which == "files" and len(paths) == 1 else None
        if Path(source.strip('"')).is_absolute():
            return Path(source.strip('"'))
        paths, _ = given_files.find(source, True, files=jobs.files, selected=jobs.in_front_now, user="", now=datetime.now,
                                    kinds=KINDS, again=lambda _: "")
        return paths[0] if len(paths) == 1 else None

    def _ask(self, question, yes, review):
        runner = self.brain.actions
        agreed = None

        def adjust(text):
            nonlocal agreed
            if confirm_reply(text, asked=question) == "yes":
                if not re.fullmatch(r"yes(?: please)?|yep|yeah|sure|ok(?:ay)?|go ahead|do it|please do", tidy(text), re.I):
                    return question
                agreed = review.revision
            return None

        def run():
            try:
                with review.lock:
                    if agreed != review.revision or not self._here():
                        return HERE
                    return yes()
            except Exception:
                return FAILED

        asked = runner._ask(question, run, themselves=True)
        runner.pending.adjust = adjust
        runner.pending.refused = lambda: self.brain.stage.forget_card("black_out")
        # The runner normally notices expiry on the next request. Don't retain a file while idle.
        expires = runner.pending.expires
        ref, pending = weakref.ref(review), weakref.ref(runner.pending)

        def expire():
            view = ref()
            if view is not None and pending() is not None and runner.pending is pending():
                with view.lock:
                    if runner.pending is pending() and time.time() >= expires:
                        view.pages.clear()
                        view.readings.clear()
                        view.literals.clear()
                        view.groups.clear()
                        if (self.brain.stage.card or {}).get("token") == view.token:
                            self.brain.stage.forget_card("black_out")

        timer = threading.Timer(max(0, expires-time.time()), expire)
        timer.daemon = True
        timer.start()
        return asked

    def _model(self, prompt, schema):
        ask = self.brain.services.ask_fn({"claude": {"model": "sonnet"}}, "black_out")
        return ask(prompt, model="gpt-6.2-sol", effort="low", sandbox="read-only", no_tools=True, personalize=False, output_schema=schema)

    def _preview(self, review, categories):
        review.find(self._model, categories)
        if not self._here():
            return HERE
        stage = self.brain.stage
        n = len(review.groups)
        line = ("I marked one match." if n == 1 else f"I marked {n} matching items.") if n else "I found no matches. Draw over anything I missed."
        if n:
            line += review.not_found()
        if review.unread:
            line += f" I couldn't read visible words on {review.unread} of the pages."
        line += " Check the marks on screen. Your original stays as it is."
        if review.pages[0].paper:
            line += " All pages become pictures without forms or notes. You won't be able to copy text."
        question = line + " Shall I save the marked copy?"

        def save():
            if "card" not in stage.open or (stage.card or {}).get("token") != review.token:
                return "The preview closed. I made no copy."
            stage.forget_card("black_out")
            return review.save()

        asked = self._ask(question, save, review)
        review.pending = weakref.ref(self.brain.actions.pending)
        self.active = weakref.ref(review)
        stage.put_up("Black out · review", unkept(LOOK), key="black_out", kind="black_out", private=True,
                     token=review.token, pages=len(review.pages), first=next((i for i in range(len(review.pages)) if review.boxes(i)), 0))
        return asked

    def from_page(self, sent):
        view, b = self.active(), self.brain
        if not view or sent.get("token") != view.token:
            return {}
        with view.lock:
            pending = view.pending()
            if not (pending and b.actions.pending is pending and pending.expires > time.time() and self._here()
                    and "card" in b.stage.open and (b.stage.card or {}).get("token") == view.token):
                return {}
            return view.change(sent)

    def handle(self, text):
        want = request(text)
        if not want:
            return None
        b = self.brain
        if b.actions:
            b.actions.trace, b.actions.heard = [], PRIVATE
            b.actions.moved_on()
        if not b.file_jobs or not self.enabled:
            return "Black out or file jobs are switched off."
        try:
            if not self._here():
                return HERE
            path = self._source(want.source)
            if not path or path.suffix.lower() not in KINDS:
                return PICK
            stamp, folder = version_fs.mark(path, inside=True), version_fs.folder_key(path.parent)
            if not 0 < stamp.size <= LIMIT:
                return WHY["large"]
            rows, why = open_pages(screenshot_reader.pixels(path, stamp), path.suffix.lower() == ".pdf")
            if why:
                return WHY.get(why, WHY["unreadable"]) + " Your original is unchanged."
            review = Review(path, stamp, folder, want, rows)
            if want.model:
                if not self._here():
                    return HERE
                return self._ask("To find those, I need to show ChatGPT or Claude the document text, with obvious numbers and addresses removed. "
                                 "Shall I do that and show you a preview?", lambda: self._preview(review, want.model), review)
            return self._preview(review, [])
        except TooLong:
            return LONG
        except Exception:
            return "I couldn't read that file safely with this computer's text reader. Your original is unchanged. " + LOOK
