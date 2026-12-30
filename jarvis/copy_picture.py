"""Copy print, including a paused frame. Only a tightly scoped follow-up can reuse the transcription."""
from __future__ import annotations

import re
import threading
from itertools import zip_longest

from . import copied, model_answers, picture_reader as pr
from .actions.pc import ActionError
from .conversation import shown, unkept
from .personality import normalize
from .selection import make_desk

_ORIGIN = rf"(?:{pr.PICTURE}|{pr.SCREEN}|{pr.POINT})"
_PART = r"(?:(?:phone|mobile) number|link|url|(?:first|second|third|fourth|last) paragraph|serial(?: number)?|(?:error )?code|error(?: message)?)"
_SPELL = r"(?:spell (?:it|that)(?: out)?|(?:read (?:it|that) )?(?:letter by letter|character by character))"
_COPY = re.compile(
    rf"(?:please |can you |could you )*copy (?:just |only |all )?(?:(?:the|this|that) )?(?:(?P<lang>{pr.LANGUAGE}) )?"
    rf"(?P<what>text|words|writing|{_PART})(?: (?:from|in|on|off|out of) (?:(?:this|that|my|the|a) )?(?P<source>{_ORIGIN}))?"
    rf"(?: (?P<point>{pr.POINT}))?(?: (?:in )?(?P<language>{pr.LANGUAGE}))?(?: (?:and )?(?P<spell>{_SPELL}))?(?: please)?")
_FOLLOW = re.compile(rf"(?:no )?(?:(?:only|just|copy) )*(?:the )?(?P<part>{_PART})|{_SPELL}")
_CODE = re.compile(r"(?:serial(?: number)?|s/n|(?:error )?code)\s*[:#=\-]?\s*([\w-]{3,64})", re.I)
_PHONE = re.compile(r"(?<!\w)\+?\d(?:[ ()./-]*\d){8,14}(?!\w)")
_ERROR = re.compile(r"\b(?:error\w*|exception|failed|failure|cannot|can't|denied|warning|fault)\b|خطأ", re.I)
_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["text", "unsure"],
           "properties": {"text": model_answers.TRANSCRIPTION, "unsure": {"type": "boolean"}}}


def part(text, what):
    if what in ("text", "words", "writing"):
        return text
    if what.endswith("paragraph"):
        at = {"first": 0, "second": 1, "third": 2, "fourth": 3, "last": -1}[what.split()[0]]
        paragraphs = re.split(r"\n[ \t]*\n+", text)
        return paragraphs[at] if at < len(paragraphs) else ""
    if what.endswith("code") or what.startswith("serial"):
        if m := _CODE.search(text):
            return m[1]
        if re.fullmatch(r"[A-Z0-9-]{3,64}", text):
            return text
        return next((t for t in text.split() if re.fullmatch(r"[\w-]{3,64}", t) and any(c.isdigit() for c in t)), "")
    if what.startswith("error"):
        for block in text.split("\n\n"):
            if _ERROR.search(block):
                lines = block.splitlines()
                start = next(i for i, line in enumerate(lines) if _ERROR.search(line))
                return "\n".join(lines[start:start+4]).strip()
        return ""
    pattern = copied._LINK if what in ("link", "url") else _PHONE
    match = pattern.search(text)
    return match[0].rstrip(".,;!?") if match else ""


def report(value, spell, warning):
    words = value.split()
    count = len(words)
    start = f"Copied {count} word{'s' if count != 1 else ''}."
    if spell:
        start += " " + unkept(", ".join("dash" if c == "-" else c for c in value))
    elif count > 1:
        start += " Starts with “" + unkept(" ".join(words[:min(count-1, 4)])[:45]) + "…”."
    elif len(value) > 3:
        start += " Starts with “" + unkept(value[:3]) + "…”."
    return start + warning


class CopyPicture:
    def __init__(self, brain):
        self.b = brain
        self.recent = None
        self.timer = None

    def forget(self):
        self.recent = None
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def handle(self, text):
        b = self.b
        said = normalize(text)
        match = _COPY.fullmatch(said)
        fresh = b.photos and b.photos.new
        previous = self.recent
        follow = previous and not fresh and _FOLLOW.fullmatch(said)
        self.forget()
        if not follow and (not match or not (fresh or match["source"] or match["point"] or match["what"].startswith(("error", "serial", "code")))):
            return
        if not b.actions or b.noting() or b.quizzing() or b.dictation and b.dictation.on or b.circling and b.circling.waiting:
            return
        if b.photos and b.photos.live or b.pipelines and b.pipelines.match(text):
            return
        b.actions.moved_on()
        b.actions.trace = []
        try:
            if follow:
                whole, kind, warning = previous
                if not pr.allowed(b, pr.Source()):
                    return pr.HERE
                if not follow["part"] and kind in ("text", "words", "writing") and (_CODE.search(whole) or re.fullmatch(r"[A-Z0-9-]{4,64}", whole)):
                    kind = "code"
                return self._copy(whole, follow["part"] or kind, not follow["part"], warning)
            item = pr.source(b, said)
            what, spell = match["what"], bool(match["spell"])
            language = pr.LANGUAGES.get(match["lang"] or match["language"], b.cfg.raw.get("copy_picture", {}).get("language", ""))
            try:
                pic, words = pr.recognize(item.image, language)
            except pr.reader.MissingLanguage:
                return self._offer(item, what, spell, pr.NO_LANGUAGE)
            if not words:
                return self._offer(item, what, spell, "I found no text here.")
            whole = pr.layout(words)
            warning = ""
            code = what.endswith("code") or what.startswith("serial")
            if code or _CODE.search(whole) or re.fullmatch(r"[A-Z0-9-]{4,64}", whole):
                second = pic.convert("L").point(lambda x: 255 if x > 145 else 0).convert("RGB")
                check = pr.layout(pr.reader.words(pr.png(second), second.size, language))
                a, z = (part(t, what if code else "code") for t in (whole, check))
                uncertain = [str(i) for i, (x, y) in enumerate(zip_longest(a, z), 1) if x != y or x in "0OIl1"]
                if uncertain:
                    warning = " I'm unsure about code positions " + ", ".join(uncertain[:10]) + "."
            if any(w.confidence is not None and w.confidence < .75 for w in words):
                warning += " Some characters are unclear. Check before using it."
            if not pr.allowed(b, item):
                return pr.HERE
            return self._copy(whole, what, spell, warning, not (item.phone or item.pointed))
        except ActionError as e:
            return str(e)
        except pr.errors():
            return "I couldn't read that picture here. Select a PNG or JPEG and try again."

    def _copy(self, whole, what, spell, warning, remember=True):
        value = part(whole, what).strip()
        if not value:
            return f"I couldn't pick out the {what}. I left the clipboard alone."
        desk = getattr(self.b.selection, "desk", None) or make_desk(self.b.actions.pc)
        if not desk:
            return "I can't reach the clipboard here."
        from .copied import changing
        with changing(desk):
            desk.put_on_clipboard(value, passing=True)  # both systems exclude this from copied.py and clipboard history
        if remember:
            self.recent = whole, what, warning
            self.timer = threading.Timer(60, self.forget)
            self.timer.daemon = True
            self.timer.start()
        return report(value, spell and (what.endswith("code") or what.startswith("serial")), warning)

    def _offer(self, item, what, spell, why):
        b = self.b
        speaker = b.away_speaker

        def confirmed():
            if b.away_speaker is not speaker or not pr.allowed(b, item):
                return pr.HERE
            try:
                images = [item.image]
                prompt = ("Transcribe only visible print, preserving lines and blank lines. "
                          "Use ? for unreadable characters, flag uncertainty. Return empty text if none.")
                if what.endswith("code") or what.startswith("serial"):
                    images.append(pr.prepared(item.image))
                    prompt += " Read the same code twice, once per view. Return it once and flag any disagreements."
                result = pr.model(b, images, prompt, _SCHEMA)
                whole = shown(result["text"]).replace("\x00", "").strip()
                if not whole:
                    return "I still couldn't read any text. I left the clipboard alone."
                warning = " I couldn't verify every character." if result["unsure"] or what.endswith("code") or what.startswith("serial") else ""
                return self._copy(whole, what, spell, warning, not (item.phone or item.pointed))
            except pr.errors():
                return "I couldn't get a reading. I left the clipboard alone."

        if "screen" not in b.cfg.routes and not b.photos:
            return why
        return b.actions._ask(f"{why} May I send this picture to ChatGPT or Claude to read it?", confirmed, themselves=True)
