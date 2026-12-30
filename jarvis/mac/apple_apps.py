"""Direct requests for the Mac's apps, including those spoken at the linked PC."""
from __future__ import annotations

import re
import time

from . import IS_MAC, airdrop, notes_app
from .shortcuts import Shortcuts
from ..actions.pc import ActionError
from ..actions.windows import web_address
from ..conversation import shown, unkept
from ..files import _NTH, _PICK, SHOWN
from ..in_front import make_in_front
from ..programs import joined
from ..quiet_hours import MacFocus
from ..reminders import _SPAN, span
from ..secrets_out import without_secrets
from ..selection import off_limits

_LIST = r"(?:what|which) (?:apple )?shortcuts do i have|(?:list|show me|what are) (?:all )?my (?:apple )?shortcuts"
_RUN = r"run (?:my |the )?(?:(.+?) (?:apple )?shortcut|(?:apple )?shortcut (?:called )?(.+?))"
_MODE = r"(?:my )?(do not disturb|study focus)"
_FOCUS = rf"(?:(?:turn|switch) on |start )?{_MODE}(?: on)?(?: for ({_SPAN}))?"
_OFF = r"(?:(?:turn|switch) (?:off (?:my )?(?:focus|study focus|do not disturb)|(?:my )?(?:focus|study focus|do not disturb) off))"
_MAC = re.compile(r"^(?:over )?on (?:my|the) mac(?: ?book)?,? ", re.I)


def parse(text):
    """Only the name comes from the request. 'This' is resolved separately, never parsed as a command."""
    t = re.sub(r"^(?:please |can you |could you )+| please$", "", text.strip(" .?!"), flags=re.I)
    if re.fullmatch(_LIST, t, re.I):
        return "shortcuts", "list", ""
    if m := re.fullmatch(_RUN, t, re.I):
        return "shortcuts", "run", m[1] or m[2]
    if m := re.fullmatch(r"run (?:my |the )?(.+?)(?: shortcut)? with this (?:link|url)", t, re.I):
        return "shortcuts", "link", m[1]
    if re.fullmatch(_OFF, t, re.I):
        return "mac_focus", "off", ""
    if m := re.fullmatch(_FOCUS, t, re.I):
        return "mac_focus", "Study" if m[1].lower().startswith("study") else "Do Not Disturb", (m[2] or "").lower()
    if re.fullmatch(r"(?:put|save|add) this (?:in|into|to) (?:my )?apple notes", t, re.I):
        return "apple_notes", "make", ""
    if m := re.fullmatch(r"(?:find|read|show me) my (?:apple )?note (?:about|on|called) (.+)", t, re.I):
        return "apple_notes", "find", m[1]
    if m := re.fullmatch(r"(?:add|append) this to my (.+?) (?:apple )?note", t, re.I):
        return "apple_notes", "append", m[1]
    if m := re.fullmatch(r"air ?drop (.+?)(?: to my (?:i ?phone|phone|i ?pad|mac(?:book)?))?", t, re.I):
        return "airdrop", "offer", m[1]


class AppleApps:
    def __init__(self, brain, workspace, config):
        self.brain, self.workspace, self.mac = brain, workspace, IS_MAC
        self.shortcuts = Shortcuts(workspace)
        self.front = make_in_front(brain.actions.pc, brain.files) if self.mac else None
        self.focus = MacFocus(self.shortcuts, config, self.automatic) if self.mac else None

    def direct(self):
        b = self.brain
        return not (b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or b.actions._locked() or
                    getattr(b.actions._job, "on", False) or
                    b.away_speaker and not getattr(b.away_speaker, "computer", False))

    def automatic(self):
        """A plan can request a window layout too. Its words must never start a shortcut."""
        from ..workspaces import parse as workspace_request

        hands = self.brain.actions
        if not self.direct() or hands.last_moment.source == "computer":
            return False
        if hands.at_work and not hands._plain:
            asked = workspace_request(hands.heard)
            return bool(asked and asked.kind == "off" and asked.name == "study")
        return True

    def _guard(self, do):
        b = self.brain
        computer = b.actions.last_moment.source == "computer"
        asked_at = time.monotonic()

        def go():
            received = b.actions.received_at
            if (not self.direct() or computer != (b.actions.last_moment.source == "computer") or
                    received is not None and received < asked_at):
                return "Ask me again yourself from the same computer."
            return do()
        return go

    def ask(self, question, do):
        return self.brain.actions._ask(question, self._guard(do), about="your Mac's apps", themselves=True)

    def choose(self, items, label, selected):
        if len(items) == 1:
            return selected(items[0])
        if len(items) > SHOWN:
            return "There are too many matches. Give me a more specific name."
        names = [label(item) for item in items]
        if any(len(name) > 500 for name in names):
            return "Those names are too long to read back safely."
        if len(set(names)) < len(names):
            return "Two have the same name. Give them different names first."
        choices = ", ".join(f"{i}. {name}" for i, name in enumerate(names, 1))
        question = self.ask(f"Which one do you mean? {unkept(choices)}", lambda: "")

        answers = [self._guard(lambda item=item: selected(item)) for item in items]

        def answer(said):
            from ..actions.runner import confirm_reply

            if confirm_reply(said) in ("yes", "no"):
                return None
            pick = _PICK.fullmatch(said.lower().strip(" ?!."))
            i = _NTH[pick["nth"]] if pick else None
            if not isinstance(i, int):
                matches = [j for j, name in enumerate(names) if joined(said) == joined(name)]
                i = matches[0] if len(matches) == 1 else None
            if i is not None and i < len(items):
                return answers[i]

        pending = self.brain.actions.pending
        pending.answer, pending.needs = answer, True
        return question

    def handle(self, text):
        b = self.brain
        request = _MAC.sub("", text)
        if not self.mac and request == text and "mac" in text.lower():
            from ..other_computer import parse as on_other

            other = on_other(text)
            if other and other.kind == "ask":
                request = other.text
        wanted = parse(request)
        if not wanted or b.noting() or b.quizzing() or b.pipelines and (b.pipelines.match(text) or b.pipelines.teaching(text)):
            return None
        kind, action, value = wanted
        if not self.direct() or shown(text) != text:
            return kind, "Ask me yourself on your Mac or linked PC."
        if action == "find" and request == text and "apple note" not in text.lower() and b.my_notes and b.my_notes._find(value):
            return None  # the user's own dictated note keeps its existing wording
        b.actions.moved_on()
        b.actions.trace, b.actions.heard = [], text
        try:
            if not self.mac:
                if b.other and b.other.about():
                    said = b.other.handle(f"On my Mac, {request}")
                    if said:
                        return kind, said
                return kind, "That's a Mac feature. Ask me on your Mac or link the two computers first."
            return kind, self._act(kind, action, value)
        except ActionError as e:
            return kind, str(e)
        except (OSError, ValueError):
            return kind, "I couldn't do that safely on the Mac."

    def _act(self, kind, action, value):
        b = self.brain
        if kind == "shortcuts":
            if action == "list":
                return self.shortcuts.listing()
            matches = self.shortcuts.find(value)
            if not matches:
                return "I couldn't find that shortcut."
            link = ""
            if action == "link":
                what, url = self.front.look() if self.front else ("", None)
                link = web_address(url) if what == "page" else ""
                if not link or without_secrets(link) != link:
                    return "Open a web page without a sign-in link first."

            def selected(item):
                def finished(result):
                    b.deeds.did("ran an Apple shortcut", why="only the shortcut knows what it changed")
                    return result
                return self.shortcuts.request(item, self.ask, link, finished=finished, exact=joined(value) == joined(item.name))
            return self.choose(matches, lambda s: s.name, selected)
        if kind == "mac_focus":
            return self.focus.request(action, span(value) if value else None, self.ask, b.stage)
        if kind == "airdrop":
            return airdrop.offer(b, value, self.front, self.workspace, self.ask)
        addition = ""
        if action != "find":
            desk = b.selection and b.selection.desk
            if desk and not off_limits(desk.front()[2]):
                addition = desk.selected()
            if not addition.strip():
                return "Highlight the text you want in Apple Notes, then ask again."
            if action == "make":
                said = notes_app.make(addition)
                b.deeds.did("made an Apple note", why="I don't delete Apple notes")
                return said
        return notes_app.find(value, self.choose, self.ask, b.deeds, addition)


def make_apple_apps(brain):
    cfg = brain.cfg
    settings = cfg.raw.get("mac_apple_apps") or {}
    if brain.actions and settings.get("enabled", True):
        return AppleApps(brain, cfg.path(cfg.codex.get("workspace", "./workspace")), settings)
