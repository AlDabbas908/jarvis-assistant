"""One local WhatsApp recording. Only the user's answer to the last playback can release it."""
from __future__ import annotations

import re
import threading
import time

from . import chat_files, group_question, slow_internet, whatsapp_files
from .actions.pc import ActionError, WhichOne
from .actions.runner import A_RECORDING, confirm_reply, plain
from .conversation import hidden, unkept
from .last_moment import Leaving
from .messages import _or, pick, spell_phone
from .voice_requests import sending

ABOUT = A_RECORDING
WHO = "Who should get your WhatsApp voice message?"
UNSURE = "I'm not sure whether WhatsApp sent it. Check the chat. I won't try again."
_CHANGE = re.compile(r"(?:send (?:it|that|the recording) to |to )([\w+][\w .'+&-]{0,48}?)(?: instead)?", re.I)
_AGAIN = re.compile(r"again|(?:try|record(?: it)?|start) again|re-?record(?: it)?", re.I)
_PLAY = re.compile(r"play (?:it|that) (?:back|again)", re.I)


class VoiceSender:
    def __init__(self, brain):
        self.brain, self.runner = brain, brain.actions
        self.mic = None  # main.run_voice installs MicrophoneNote
        self.folder = brain.cfg.path(brain.cfg.codex.get("workspace", "./workspace")) / ".jarvis_voice_pending"
        self.data = self._timer = None
        self._lock = threading.RLock()
        self._approved_take = None

    def recover(self):
        """An empty directory before yes. A crash during the upload can leave a file too.
        Never resume it, never follow a link or erase unrelated files."""
        if not self.folder.exists():
            return ""
        try:
            if self.folder.is_symlink() or self.folder.is_junction():
                raise OSError
            files = list(self.folder.iterdir())
            for path in files:
                if re.fullmatch(r"voice-[0-9a-f]{16}\.ogg", path.name):
                    path.unlink()
            self.folder.rmdir()
        except OSError:
            return "I couldn't remove the temporary voice recording. Please check my workspace."
        return "I deleted the unfinished voice recording. " + (UNSURE if files else "It wasn't sent.")

    def waiting(self):
        p = getattr(self.runner, "pending", None)
        return bool(p and getattr(p, "about", None) == ABOUT and not p.parked and self.runner.awaiting())

    def _here(self):
        b = self.brain
        return not (b.away_speaker or b.on_schedule or b.perhaps_not_me or b.always_allow.standing_in or
                    b.always_allow.redoing or self.runner.last_moment.source not in ("", "voice", "typed") or
                    b.guard and b.guard.guarding or getattr(getattr(b.stage, "lock", None), "up", False) or self.runner._locked())

    def handle(self, text):
        """Own only direct requests, and changes to the particular recording waiting here."""
        who = sending(text)
        if who is None and not self.waiting():
            return None
        if self.brain._mid_something() or self.brain.pipelines and self.brain.pipelines.match(text):
            return None
        self.brain.settle()
        with self._lock:
            if not self._here():
                return "Please ask me directly at this computer for a voice message."
            if who is None:
                if not self.waiting():
                    return None
                # A new send is neither a contact name nor an edit to this recording.
                if chat_files.asked(text) or group_question.asked(text):
                    self.runner._drop_pending()
                    self._forget()
                    return None
                self.runner.trace, self.runner.heard = [], text
                result = self.brain._answer_pending(text)
                if self.data and not self.waiting():
                    self._forget()  # a blocked answer also ends the review
                return result
            self.runner.trace, self.runner.heard = [], text
            self.runner.moved_on()
            self._forget()
            if not self.runner.messages or not self.runner.messages.whatsapp:
                return "Sending WhatsApp messages is switched off."
            if not self.mic:
                return "I need my microphone and the voice window to record a message."
            return self._choose(who)

    def _forget(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self.data = self._approved_take = None
        return self.recover()

    def _cancel(self):
        return self._forget() or "Cancelled. Nothing was sent."

    def _expire(self):
        with self._lock:
            if self._timer is threading.current_thread():
                self._forget()

    def _ask(self, question, *, answer=None, leaving=None):
        # Neither a contact from the page nor a phone number belongs in the runner's
        # trace or in its explanation to the planner.
        r = self.runner
        r._ask(hidden(question), self._cancel, about=ABOUT, sending=bool(leaving), leaving=leaving)
        r.bind_message()
        p = r.pending
        p.answer, p.needs, p.refused = answer, not leaving, self._cancel
        p.whole = question
        if self.data:
            if self._timer:
                self._timer.cancel()
            self._timer = threading.Timer(max(0, p.expires - time.time()), self._expire)
            self._timer.daemon = True
            self._timer.start()
        return question

    def _who(self, question=WHO, options=()):
        def choose(text):
            if not self._here() or confirm_reply(text, sending=True) == "no":
                return None
            if confirm_reply(text, sending=True) == "yes":
                return lambda: self._who(question, options)
            said = re.sub(r"^(?:to|for) ", "", plain(text), flags=re.I)
            if re.search(r"^(?:what|when|who|how|why|where|open|read|show|remind|play|turn|stop|tell)\b", said, re.I):
                return None
            i = pick(said, [label for _, label in options]) if options else None
            if i is not None:
                said = options[i][0]
            if re.fullmatch(r"[\w+][\w .'+&-]{0,48}", said):
                return lambda: self._choose(said)
        return self._ask(question, answer=choose)

    def _choose(self, who):
        self._approved_take = None
        try:
            self.mic.check()
        except ActionError as e:
            self._forget()
            return str(e)
        if not who or re.fullmatch(r"him|her|them|someone|somebody|my friend|me", who, re.I):
            return self._who()
        try:
            chat_files.check_recipient(who)
        except ActionError as e:
            return self._who(str(e))
        if re.search(r"\band\b|&", who, re.I):
            return self._who("Just one person. " + WHO)
        try:
            person = self.runner.messages.whose(who)
        except WhichOne as e:
            options = [(key, label if key == label else f"{label} {key}") for key, label in e.people]
            if len(set(options)) != len(options):
                return self._who("Two people have that name. What's their number?")
            return self._who(f"Which one, {unkept(_or([label for _, label in options[:4]]))}?", options)
        except ActionError as e:
            if e.__cause__:
                self._forget()
                return "I couldn't reach your linked WhatsApp. Nothing was sent."
            return self._who("I couldn't find them. What name or number should I use?")
        try:
            chat_files.check_recipient(person["whatsapp"] or person["name"])
        except ActionError as e:
            return self._who(str(e))
        return self._review(person)

    def _review(self, person, again=False):
        if not self._here():
            return self._cancel()
        try:
            if again:
                self.data = None
            if not self.folder.exists():
                self.folder.mkdir(mode=0o700, parents=True)
            if self.folder.is_symlink() or self.folder.is_junction() or any(self.folder.iterdir()):
                raise OSError
            self.data = self.mic.review(self.data)
        except ActionError as e:
            self._forget()
            return str(e)
        except Exception:
            self._forget()
            return "I couldn't record and play that back. Nothing was sent."
        if not self.data:
            return self._cancel()
        phone = person["phone"]
        recipient = person["whatsapp"] or person["name"]
        if phone:
            number = spell_phone(phone, self.runner.messages.contacts.country)
            recipient = number if re.search(r"\d", person["name"]) else f"{person['name']}, {number}"
        question = f"That's for {unkept(recipient)} on WhatsApp, as a sound file. Shall I send it?"

        # A callback left over from a different recipient or take cannot send this one.
        token = self._approved_take = object()

        def answer(text):
            if self.runner.pending.parked:
                return self._cancel if confirm_reply(text, sending=True) == "yes" else None
            if not self._here():
                return self._cancel
            said = re.sub(r"^(?:no|actually)[, ]+", "", text.strip(" .!?"), flags=re.I)
            if m := _CHANGE.fullmatch(plain(said)):
                return lambda: self._choose(m[1])
            if _AGAIN.fullmatch(said) or _PLAY.fullmatch(said):
                return lambda: self._review(person, again=bool(_AGAIN.fullmatch(said)))
            if confirm_reply(text, sending=True) == "yes":
                typed = self.brain.always_allow.typed_at
                if self.runner.last_moment.source == "typed" and typed and typed < self.runner.pending.asked:
                    return self._cancel
                # The general confirmation grammar also accepts "that's it".
                # A recording stop phrase is never permission to send one.
                if re.fullmatch(r"yes|yeah|yep|yup|send it|go ahead", plain(text), re.I):
                    return send
                return lambda: self._review(person)

        def send():
            if token is not self._approved_take:
                return "That confirmation has expired."
            return self._send(person)

        send.sends = True  # the normal undo interval, only for a yes
        return self._ask(question, answer=answer, leaving=lambda: Leaving(recipient, "Voice recording", "WhatsApp"))

    def _send(self, person):
        with self._lock:
            data, self.data = self.data, None  # consumed before the first page operation, even on error
            if not data or not self._here():
                return self._cancel()
            try:
                self.mic.check()
            except ActionError as e:
                self._forget()
                return str(e)
            try:
                got = whatsapp_files.send_recording(self.runner.messages.whatsapp, person, self.folder, data)
            except Exception:
                got = ""
            finally:
                cleanup = self._forget()
            if cleanup and self.folder.exists():
                return cleanup + " " + UNSURE
            if got in ("sent", "delivered", "read"):
                return "WhatsApp shows your recording as sent."
            return slow_internet.unsure(self.runner, "the WhatsApp chat") or UNSURE
