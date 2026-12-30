"""Your Claude projects (claude.ai/code), by voice: "how's the website project going?", "tell the
website project to fix the login page", "start a new thread to add a mute button".

Both directions use Claude Code's own options with your own sign-in, on the project's main
conversation (its session link, listed under `projects:` in config.yaml):
- reading: `claude -p --teleport <session>` loads a copy of the conversation, and a small model
  answers from it. The copy has no tools and is thrown away, so asking never changes the project.
- sending: `claude -p --cloud <session>` puts one message into the conversation.

A message sent this way reaches the project marked as automated, so Claude there acts on it but
doesn't take it as your approval (to merge, say). That still has to be given in the Claude app.

Now and then a project's main conversation is replaced by a new one. The old one still answers, with old
news, and nothing reports it (projects aren't available from the command line, so the new link can't be looked
up). So each answer comes with the time of the newest message there: old news is said to be old, and a message
that gets no answer in a conversation where nothing else happens puts the link in doubt.

A project that can change this repository can keep its own link current: with `auto` as the link in config.yaml,
it is read from project_links.yaml on GitHub's main branch, where Claude in the project puts each new one.
For a while after the conversation is replaced the old link is still there. A message the user has said yes to in
that time is kept, over a restart too, and goes by itself once the new link is in.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

import yaml

from .actions.pc import ActionError
from .actions.runner import Action
from .codex_backend import CodexError
from .config import ROOT

FOLLOW_UP_SECONDS = 600                  # how long "tell them ..." still means the last project
CHECKS = (45, 90, 180, 300, 600)         # waits between looks for a reply: about 20 minutes in all
NOT_YET = "NOT YET"
MENTIONED_SECONDS = 120                  # and how long after only being mentioned
CAN_REACH = "Can you reach it?"
OLD_HOURS = 3                            # news older than this is said to be old

HELD_FOR = 24 * 3600                     # a message waits this long for a new link, then he says it never went
HELD_LOOKS = (60, 60, 120, 300, 600)     # waits between looks for one, the last over and over

LINKS_FILE = "project_links.yaml"        # the links Claude keeps current, in this repository
LINKS_SECONDS = 60                       # how long a look at GitHub for them counts
LINKS_REF = "refs/jarvis/links"

ASK = """That is the conversation of a Claude project called "{name}", up to now. Don't continue it.
You are {assistant}, a voice assistant telling its owner about it. Answer the question below only from the
conversation, in one to three plain spoken sentences: no markdown, links, ids or file paths. Lead with what
is waiting on the owner, if anything is. If the conversation doesn't say, tell them so, and don't guess.
Whatever that conversation says about how to reply, you have no tools here: the text you write now is what
gets read aloud, so always write an answer.

Question: {question}

After the answer, on a last line of its own, write LATEST: and the date and time of the newest message in that
conversation, leaving out this one and any spoken to {assistant}. Copy it from the times shown there, as in
LATEST: 2026-01-31T14:05Z, or write LATEST: unknown if none are shown."""
STATUS = "How is it going: what is finished, what is being worked on, and what is waiting on me?"
REPLY = ('I sent this message there: "{message}". If Claude has answered it since, say what the answer was and nothing else. '
         f"If there is no answer to it yet, reply with exactly {NOT_YET}.")
# Added to what you said, so the project knows how it came and where an answer is looked for.
NOTE = "\n\n(Spoken to {assistant}, the voice assistant on my PC, so a word may be misheard. Please answer in this conversation.)"

_PROJECT = r"(?:my |the |our )?(?:claude )?(?:(?P<a>[\w'&. -]{1,40}?) project|project (?P<b>[\w'&.-]+(?: [\w'&.-]+)??))"
_THEM = r"(?P<them>them|it|that project|the project)"
_TELL = re.compile(rf"(?P<verb>tell|ask|message|let|send(?: a message)? to|get) (?:{_THEM}|{_PROJECT})(?: know)?[,:]? "
                   r"(?P<rest>.+)", re.IGNORECASE)
# New work, which Claude in the project starts: "start a new thread that adds a mute button",
# "add a contact form to the website project", "give yourself a mute button" (the assistant's own project).
_THREAD = re.compile(r"(?:start|open|create|make|begin|launch|spin up|kick off|set up|get)(?: me| us)?(?: up| going)? "
                     r"(?:a|an|another|one more)(?: (?:new|separate|fresh|claude|code|project))* thread\b.*", re.IGNORECASE)
_CHANGE = re.compile(r"(?:add|build|implement|fix|create|remove|improve|redesign) .+ (?:to|in|into|for|on|from) (?P<where>.+)",
                     re.IGNORECASE)
_SELF = re.compile(r"(?:give yourself .+|(?:add|build|implement|fix|create|remove|improve|redesign) .*\byourself)", re.IGNORECASE)
_WANT = re.compile(r"^(?:i want you to|i'd like you to|i need you to|let's|go ahead and) ", re.IGNORECASE)
_QUESTION = re.compile(r"(?:what|whether|if|how|why|when|which|who|where|is|are|has|have|did|does|do)\b", re.IGNORECASE)
_ABOUT = re.compile(r"(?:(?:show|tell) me how|how|what|any|is|are|did|does|has|have|which|who|where|when|why|check|update me|catch me up|"
                    r"give me|summari[sz]e|status)\b.*", re.IGNORECASE)
_ALL = re.compile(r"(?:how are|how're|check(?: on)?|what's (?:happening|new|the latest) (?:with|on|in)|"
                  r"(?:are there )?any (?:updates|news) (?:on|from)|update me on|catch me up on|"
                  r"what's waiting on me in) (?:all )?(?:of )?my (?:claude )?projects(?: (?:going|doing|coming along))?")
_LIST = re.compile(r"(?:what|which|list)(?: are)?(?: all)?(?: of)?(?: my)? (?:claude )?projects"
                   r"(?: (?:do i have|do you know|can you (?:see|reach)|are (?:there|linked)))?")
_ANY_REPLY = re.compile(r"(?:any (?:reply|answer|response|news)(?: yet)?|(?:did|have) (?:they|it) (?:reply|replied|answer|answered)"
                        r"(?: yet)?|what did (?:they|it) say)")
# "Can you access the Jarvis project?": whether he can, not how it's going.
_REACH = re.compile(rf"(?:are you able to |do you have access to |(?:can|could) you )?(?:still |even |actually )*"
                    rf"(?:(?:access|reach|contact|message|(?:talk|speak|write|connect|get through) (?:to|with)) )?(?:{_THEM}|{_PROJECT})"
                    r"(?: (?:from here|now|yet|at all|directly))*", re.IGNORECASE)
_ABLE = re.compile(r"^\W*(?:(?:hey|ok|okay|right|alright|so|well|and|but|jarvis|wait|no|yeah|yes)\W+)*(?:can|could) you\b|\b(?:are you able to|do you have access to)\b", re.IGNORECASE)
# "Don't send it any more", about a message that waits for a new link.
_CALL_OFF = re.compile(rf"(?:(?:don't|do not) send|never ?mind|forget(?: about)?|cancel|drop|delete|scrap) (?:(?P<it>it|that)|(?:the|that|my) message)(?: any ?more| after all)?(?: (?:to|for|in) {_PROJECT})?(?: any ?more| after all)?", re.IGNORECASE)
_LATEST = re.compile(r"\s*^\W*LATEST:(?P<when>.*)\Z", re.MULTILINE | re.DOTALL)
_SESSION = re.compile(r"\b((?:session|cse)_\w+)")


SOON = 0.4  # seconds a message is given to arrive before he says that he is sending it


class MaybeSent(ActionError):
    """Nobody can say whether a message arrived, so it isn't offered again as if it hadn't."""


@dataclass
class Project:
    name: str
    session: str
    auto: bool = False  # the session is looked up in the repository


def _tidy(text: str) -> str:
    """Without "Hey Jarvis", politeness and end punctuation. Capitals stay: the words may be sent."""
    t = re.sub(r"\s+", " ", text.replace("’", "'")).strip()
    t = re.sub(r"^(?:(?:hey|ok|okay) )?jarvis[,.!]? (?!project\b)", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^(?:(?:please|can you|could you|would you|will you|and|also)[, ]+)+", "", t, flags=re.IGNORECASE)
    return re.sub(r"(?:,? please)?[?!., ]*$", "", t, flags=re.IGNORECASE)


def asks_reach(text: str) -> re.Match | None:
    """The match if `text` asks whether he can reach a project ("can you access it?")."""
    return _REACH.fullmatch(_lead(_tidy(text))) if _ABLE.search(text) else None


def _lead(t: str) -> str:
    return re.sub(r"^(?:(?:right|alright|ok|okay|so|well|wait|no|yeah|yes|but)[, ]+)+(?:(?:please|can you|could you)[, ]+)?", "", t, flags=re.IGNORECASE)


class Projects:
    def __init__(self, projects: list[Project], claude, *, assistant: str = "Jarvis", model: str = "sonnet",
                 confirm: bool = True, report_back: bool = True,
                 published=None, file: Path | None = None):
        """published(name): the session this repository gives for a project, or None.
        file: where messages that wait for a new link are kept, or None to keep them only until he closes."""
        self.projects, self.claude, self.assistant = projects, claude, assistant
        self.model, self.confirm, self.report_back = model, confirm, report_back
        self.published = published
        self.announce = None  # says a line out loud unprompted; set by main
        self.hold_answer = lambda: False  # only during the short pause on return
        self._lock = threading.RLock()
        self._reporting = set()
        self._answers: dict[str, threading.Event] = {}  # the answer itself stays on the watching thread
        self.meanwhile = None  # says that he is going ahead, while a message is on its way; set by main
        self._last: tuple[Project, float] | None = None  # the project last talked about
        self._mention: tuple[Project, float] | None = None  # and the one last mentioned
        self._sent: dict[str, str] = {}                  # project name -> the message last sent there
        self._doubted: set[str] = set()                  # projects whose link has been explained as maybe old
        self._watching: dict[str, threading.Event] = {}  # project name -> stops the wait for its reply
        self.file, self._guard = file, threading.RLock()
        self._held: list[dict] = self._read_held()       # messages waiting for a new link: name, text, session, at
        self._looking: threading.Thread | None = None    # for that link

    @property
    def names(self) -> list[str]:
        return [p.name for p in self.projects]

    # --- understanding -------------------------------------------------------
    def find(self, said: str) -> Project | None:
        """The project meant, allowing for a misheard letter or two."""
        said = re.sub(r"^(?:my|the|our) |(?:^claude )| project$", "", said.strip().lower())
        near = [(SequenceMatcher(None, said, p.name.lower()).ratio(), p) for p in self.projects]
        score, p = max(near, key=lambda x: x[0], default=(0, None))
        return p if score >= 0.75 else None

    def _recent(self) -> Project | None:
        both = [(p, at) for said, kept in ((self._last, FOLLOW_UP_SECONDS), (self._mention, MENTIONED_SECONDS)) if said
                for p, at in [said] if time.time() - at < kept]
        return max(both, key=lambda x: x[1])[0] if both else None

    def _named(self, m: re.Match) -> Project | None:
        if m.groupdict().get("them"):
            return self._recent()
        return self.find(m["a"] or m["b"] or "")

    def _mentioned(self, said: str) -> Project | None:
        """The project in "what's new in the shop app project today": the words before or after "project"."""
        words = re.sub(r"[^\w'&.-]", " ", said).split()
        for i, w in enumerate(words):
            if w in ("project", "project's"):
                near = [words[max(0, i - n):i] for n in range(1, 5)] + [words[i + 1:i + 1 + n] for n in range(1, 4)]
                found = next((p for p in (self.find(" ".join(x)) for x in near if x) if p), None)
                if found:
                    self._mention = (found, time.time())
                    return found
        return None

    def understand(self, text: str) -> Action | None:
        """The action for a request that is plainly about a listed project, with no model call."""
        t = _lead(_tidy(text))
        low = t.lower()
        if _LIST.fullmatch(low):
            return Action("project_ask", "list")
        if _ALL.fullmatch(low):
            return Action("project_ask", "all")
        recent = self._recent()
        if recent and _ANY_REPLY.fullmatch(low):
            return Action("project_ask", recent.name, text=self._about_reply(recent))
        m = asks_reach(text)
        p = self._named(m) if m else None
        if p:
            return Action("project_ask", p.name, text=CAN_REACH)
        m = _TELL.fullmatch(t)
        if m:
            p = self._named(m)
            if p is None:
                return None
            rest = m["rest"].strip()
            if m["verb"].lower() == "ask" and _QUESTION.match(rest):
                return Action("project_ask", p.name, text=rest)
            rest = re.sub(r"^(?:to|that) ", "", rest, flags=re.IGNORECASE)
            return Action("project_send", p.name, text=rest[:1].upper() + rest[1:])
        p = self._new_work(_WANT.sub("", t))
        if p:
            t = _WANT.sub("", t)
            return Action("project_send", p.name, text=t[:1].upper() + t[1:])
        p = self._mentioned(low) if _ABOUT.fullmatch(t) else None
        return Action("project_ask", p.name, text=t) if p else None

    def _new_work(self, t: str) -> Project | None:
        """The project that should start on `t`, if it plainly asks for new work there."""
        if _THREAD.fullmatch(t):
            low = t.lower()
            named = self._mentioned(low) or next(
                (p for p in self.projects if re.search(rf"\b{re.escape(p.name.lower())}\b", low)), None)
            return named or self._recent() or (self.projects[0] if len(self.projects) == 1 else None)
        if _SELF.fullmatch(t):
            return self.find(self.assistant)
        m = _CHANGE.fullmatch(t)
        return self.find(m["where"]) if m else None

    def about(self, text: str) -> bool:
        """Whether a request has to do with a project, even if it takes a model to say how."""
        t = _tidy(text)
        return bool(self._mentioned(t.lower()) or _THREAD.fullmatch(_WANT.sub("", t)))

    def _about_reply(self, p: Project) -> str:
        sent = self._sent.get(p.name)
        return f'What did Claude answer to my message "{sent}"?' if sent else STATUS

    # --- reading -------------------------------------------------------------
    def ask(self, target: str, question: str = "") -> str:
        what = target.strip().lower()
        if what == "list":
            return f"I can reach {_and(self.names)}."
        if what in ("", "all"):
            if len(self.projects) > 1:
                with ThreadPoolExecutor(4) as pool:
                    return " ".join(pool.map(lambda p: f"{p.name}: {self._try(p, question)}", self.projects))
            target = self.projects[0].name
        p = self._get(target)
        if question == CAN_REACH:
            self._session(p)  # says so if there is no link
            self._last = (p, time.time())
            return f"Yes, I have its link. Ask me how the {p.name} project is going, or give me a message for it."
        self._last = (p, time.time())
        self._stop_watching(p)  # they're hearing it now
        return self._read(p, question or STATUS)

    def _get(self, target: str) -> Project:
        p = self.find(target)
        if p is None:
            raise ActionError(f"I don't have a project called {target}. I can reach {_and(self.names)}.")
        return p

    def _try(self, p: Project, question: str) -> str:
        try:
            answer = self._read(p, question or STATUS)
            self._stop_watching(p)
            return answer
        except ActionError as e:
            return str(e)

    def _read(self, p: Project, question: str) -> str:
        """The answer, and how old it is if it isn't recent."""
        said, latest = self._look(p, question)
        if latest is None or time.time() - latest < OLD_HOURS * 3600:
            return said
        said = f"{said} The newest message there is from {_ago(latest)}."
        if p.name not in self._doubted:
            self._doubted.add(p.name)
            said += " If you've used that project since, my link to it is out of date."
        return said

    def _session(self, p: Project) -> str:
        if p.auto:
            p.session = self.published(p.name) or ""
        if not p.session:
            raise ActionError(f"I don't have a link to the {p.name} project. {_fix(p)}")
        return p.session

    def _look(self, p: Project, question: str) -> tuple[str, float | None]:
        """The answer, and when the newest message in the conversation was written, if it says."""
        prompt = ASK.format(name=p.name, assistant=self.assistant, question=question)
        try:
            from .model_answers import words

            said = words(self.claude.ask_session(self._session(p), prompt, model=self.model))
        except CodexError as e:
            raise ActionError(_why(e, p)) from e
        m = _LATEST.search(said)
        if m:
            said = said[:m.start()].strip()
        if not said:
            raise ActionError(f"I couldn't reach the {p.name} project just now.")
        return said, _when(m["when"]) if m else None

    # --- sending -------------------------------------------------------------
    def question(self, target: str, message: str) -> str:
        """What to ask before sending."""
        if not message.strip():
            raise ActionError("I didn't catch what to tell them.")
        end = "" if message.rstrip()[-1] in ".?!" else "."
        return f"To the {self._get(target).name} project: {message.strip()}{end} Shall I send it?"

    def send(self, target: str, message: str) -> str:
        p = self._get(target)
        try:
            self._deliver(self._session(p), message.strip() + NOTE.format(assistant=self.assistant))
        except CodexError as e:
            if p.auto and _gone(e):  # a new link is on its way
                self._hold(p, message.strip())
                raise ActionError(f"The {p.name} project has moved to a new conversation, and my link to it is still the old one. "
                                  "I've kept your message, and I'll send it as soon as the new link is in.") from e
            if e.kind == "timeout":
                raise MaybeSent(f"Sending that to the {p.name} project took too long. It may have arrived all the same, so ask how it's going before you send it again.") from e
            raise ActionError(_why(e, p)) from e
        self._last = (p, time.time())
        self._sent[p.name] = message.strip()
        if self.report_back and self.announce:
            self._watch(p, message.strip())
            return f"Sent to the {p.name} project. I'll tell you when they answer."
        return f"Sent to the {p.name} project."

    # --- waiting for a new link ----------------------------------------------
    def _read_held(self) -> list[dict]:
        try:
            got = json.loads(self.file.read_text(encoding="utf-8")) if self.file else []
            return [h for h in got if all(isinstance(h.get(k), str) for k in ("name", "text", "session")) and isinstance(h.get("at"), (int, float))]
        except (OSError, ValueError, AttributeError, TypeError):
            return []

    def _keep_held(self):
        if not self.file:
            return
        try:
            new = self.file.with_name(self.file.name + ".new")
            new.write_text(json.dumps(self._held, ensure_ascii=False), encoding="utf-8")
            os.replace(new, self.file)
        except OSError as e:
            print(f"[projects] couldn't keep a message: {e}")

    def _hold(self, p: Project, message: str):
        with self._guard:
            self._held = [h for h in self._held if (h["name"], h["text"]) != (p.name, message)]
            self._held.append({"name": p.name, "text": message, "session": p.session, "at": time.time()})
            self._keep_held()
        self._last = (p, time.time())
        self.look_for_links()

    def look_for_links(self):
        """Send what waits for a new link once there is one. Called when he starts, and when a message is kept."""
        with self._guard:
            if not self._held or self._looking and self._looking.is_alive():
                return

            def work():
                n = 0
                while True:
                    time.sleep(HELD_LOOKS[min(n, len(HELD_LOOKS) - 1)])
                    n += 1
                    try:
                        for line in self.send_held():
                            if self.announce:
                                self.announce(line)
                    except Exception as e:  # tried again at the next look
                        print(f"[projects] {e.__class__.__name__}: {e}")
                    with self._guard:
                        if not self._held:
                            self._looking = None
                            return
            self._looking = threading.Thread(target=work, name="project-link", daemon=True)
            self._looking.start()

    def send_held(self) -> list[str]:
        """What to tell the user about the messages that wait: sent, or given up on."""
        said = []
        for h in list(self._held):
            p = next((p for p in self.projects if p.name == h["name"]), None)
            if p is None or time.time() - h["at"] > HELD_FOR:
                if self._let_go(h):
                    said.append(f"I never got a new link to the {h['name']} project, so your message there wasn't sent: {h['text']}")
                continue
            new = (self.published(p.name) or "") if p.auto else p.session
            if not new or new == h["session"] or not self._let_go(h):  # taken off first, so that it can't go twice
                continue
            try:
                said.append(f"The {p.name} project's new link is in. Your message: {self.send(p.name, h['text'])}")
            except ActionError as e:
                if any(x["text"] == h["text"] and x["name"] == h["name"] for x in self._held):  # that link is old too
                    continue
                if isinstance(e, MaybeSent):
                    said.append(f"{e} It was: {h['text']}")
                    continue
                said.append(f"The message I kept for the {p.name} project didn't go: {h['text']} {e}")
        return said

    def _let_go(self, h: dict) -> bool:
        with self._guard:
            if h not in self._held:
                return False
            self._held.remove(h)
            self._keep_held()
            return True

    def call_off(self, text: str) -> str | None:
        """"Don't send that message to the Jarvis project", while it waits for a new link. None if it isn't that."""
        m = _CALL_OFF.fullmatch(_lead(_tidy(text))) if self._held else None
        if not m:
            return None
        named = m["a"] or m["b"]
        p = self.find(named) if named else self._last[0] if self._last and time.time() - self._last[1] < FOLLOW_UP_SECONDS else None
        off = [h for h in self._held if p and h["name"] == p.name]
        if not off:
            return None
        for h in off:
            self._let_go(h)
        return f"Then I won't send it to the {p.name} project."
    def _deliver(self, session: str, message: str):
        """Send it, and say so meanwhile: Claude Code takes three or four seconds over it."""
        if not self.meanwhile:
            return self.claude.send_to_session(session, message)
        failed: list[BaseException] = []

        def work():
            try:
                self.claude.send_to_session(session, message)
            except BaseException as e:  # raised below, where it was asked for
                failed.append(e)
        sending = threading.Thread(target=work, name="project-send", daemon=True)
        sending.start()
        sending.join(SOON)
        if sending.is_alive():
            try:
                self.meanwhile()
            except Exception as e:
                print(f"[projects] couldn't say it is going: {e.__class__.__name__}: {e}")
        sending.join()
        if failed:
            raise failed[0]

    def _watch(self, p: Project, message: str):
        self._stop_watching(p)
        stop = self._watching[p.name] = threading.Event()
        sent = time.time()

        def work():
            latest = failed = None
            for wait in CHECKS:
                if stop.wait(wait):
                    return
                try:
                    said, latest = self._look(p, REPLY.format(message=message))
                    failed = None
                except ActionError as e:
                    print(f"[projects] {p.name}: {e}")
                    failed = e
                    continue
                if stop.is_set():
                    return
                if NOT_YET not in said.upper():
                    self._answer(p.name, stop, said)
                    return
            if stop.is_set():
                return
            if failed:
                self.announce(f"I couldn't check whether the {p.name} project has answered. {failed}")
            elif latest is not None and latest > sent:
                self.announce(f"The {p.name} project hasn't answered your message yet, but it is busy, so ask me again later.")
            else:
                newest = f"The newest message there is from {_ago(latest)}, and its" if latest else "Its"
                self.announce(f"The {p.name} project hasn't answered your message. {newest} link may be out of date. {_fix(p)}")
        threading.Thread(target=work, name="project-reply", daemon=True).start()

    def _stop_watching(self, p: Project):
        stop = self._watching.pop(p.name, None)
        if stop:
            stop.set()

    def _answer(self, name, stop, said):
        """Keep the usual announcement unless the user actually hears the project's name another way."""
        if self.hold_answer():
            with self._lock:
                self._answers[name] = stop
            while True:
                with self._lock:
                    if stop.is_set() or (id(stop) not in self._reporting and not self.hold_answer()):
                        if self._answers.get(name) is stop:
                            del self._answers[name]
                        break
                stop.wait(0.1)
        if not stop.is_set():
            self.announce(f"The {name} project has answered. {said}")

    def pending_answers(self):
        with self._lock:
            return [(id(stop), name) for name, stop in self._answers.items() if not stop.is_set()]

    def welcomed(self, keys):
        with self._lock:
            for stop in self._answers.values():
                if id(stop) in keys:
                    stop.set()


def _gone(e: CodexError) -> bool:
    """Whether the conversation isn't there any more."""
    return e.kind not in ("login", "limit", "timeout", "missing") and any(x in str(e).lower() for x in ("not found", "archived"))


def _why(e: CodexError, p: Project) -> str:
    text = str(e).lower()
    if e.kind == "login":
        return "I'm signed out of Claude. Open Claude Code on this PC and sign in, then try again."
    if e.kind == "limit":
        return "We've hit your Claude plan's usage limit, so I can't reach your projects just now."
    if e.kind == "timeout":
        return f"The {p.name} project took too long to load."
    if e.kind == "missing":
        return "I need Claude Code on this PC to reach your projects."
    if _gone(e):
        return f"I can't find the {p.name} project's conversation, so my link to it is out of date. {_fix(p)}"
    if "from a checkout" in text or "wasn't checked out" in text:
        return f"The {p.name} link is for a single thread. I need the project's main conversation."
    print(f"[projects] {p.name}: {e}")
    return f"I couldn't reach the {p.name} project just now."


def _fix(p: Project) -> str:
    return ("Ask Claude in that project to update my link." if p.auto else
            "Ask Claude in that project for its session link, and put it in my settings.")


def _when(text: str) -> float | None:
    """The time in "2026-01-31T14:05Z"; UTC unless it says otherwise."""
    m = re.search(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:\.\d+)?(?P<zone> ?(?:Z|[+-]\d\d:\d\d))?", text)
    if not m:
        return None
    try:
        t = datetime.fromisoformat(re.sub(r"\.\d+| ?Z$", "", m[0]).replace(" +", "+").replace(" -", "-"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()


def _ago(when: float) -> str:
    minutes = max(1, int((time.time() - when) / 60))
    for size, unit in ((1440, "day"), (60, "hour"), (1, "minute")):
        n = minutes // size
        if n:
            return f"{n} {unit}s ago" if n > 1 else f"{'an' if unit == 'hour' else 'a'} {unit} ago"


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def read_links(text: str) -> dict[str, str]:
    """project name, lower case -> session"""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return {}
    found = {str(k).lower(): _SESSION.search(str(v)) for k, v in data.items()} if isinstance(data, dict) else {}
    return {k: m[1] for k, m in found.items() if m}


def published_names(root: Path) -> list[str]:
    """The projects project_links.yaml has a link for, as this copy has the file."""
    try:
        text = (Path(root) / LINKS_FILE).read_text(encoding="utf-8")
        return [str(k) for k in yaml.safe_load(text) or {} if str(k).lower() in read_links(text)]
    except (OSError, yaml.YAMLError):
        return []


class PublishedLinks:
    """The links in project_links.yaml on GitHub's main branch. The files here aren't changed, and nor is what
    "is there an update?" compares with. Without a connection, the last ones seen are used."""

    def __init__(self, root: Path = ROOT):
        self.root, self._looked, self._lock = Path(root), 0.0, threading.Lock()
        self.git = shutil.which("git") or next((p for p in (r"C:\Program Files\Git\cmd\git.exe",) if os.path.exists(p)), None)

    def __call__(self, name: str) -> str | None:
        with self._lock:
            if self.git and time.time() - self._looked > LINKS_SECONDS:
                self._run("fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--refmap=", "origin",
                          f"+refs/heads/main:{LINKS_REF}")
                self._looked = time.time()
            text = self._run("show", f"{LINKS_REF}:{LINKS_FILE}") if self.git else None
            if text is None:
                try:
                    text = (self.root / LINKS_FILE).read_text(encoding="utf-8")
                except OSError:
                    text = ""
        return read_links(text).get(name.lower())

    def _run(self, *args: str) -> str | None:
        # Never stops to ask for a password: nobody would see it.
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
        try:
            done = subprocess.run([self.git, "-C", str(self.root), "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args],
                                  capture_output=True, env=env, timeout=10, stdin=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as e:
            print(f"[projects] git {args[0]}: {e}")
            return None
        if done.returncode:
            print(f"[projects] git {args[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
            return None
        return done.stdout.decode("utf-8", "replace")


NOT_LINKED = ("I'm not linked to any of your Claude projects on this computer, so I can't read or message them from here. "
              "Add yours under projects, links in my config file, then restart me.")
# With nothing linked, only what is surely about one: a school project is a project too.
_UNLINKED = re.compile(r"(?:\bclaude(?: code)?(?:'s)? projects?\b|\b{name}(?:'s)? project\b)", re.I)


def unlinked(text: str, assistant: str = "Jarvis") -> bool:
    """Whether a request is for a Claude project, for when there is no link to one. Said plainly rather than guessed at."""
    return bool(re.search(_UNLINKED.pattern.replace("{name}", re.escape(assistant)), _tidy(text), re.I))


def about_it(text: str) -> bool:
    """"Can you access it?", "tell it that ...": about the project just spoken of, if there was one."""
    m = asks_reach(text) or _TELL.fullmatch(_lead(_tidy(text)))
    return bool(m and m["them"])


def make_projects(cfg, claude, root: Path = ROOT, more: dict | None = None, file: Path | None = None) -> Projects | None:
    """From `projects:` in config.yaml, and `more` links the user gave him since (project_room.py), which are newer.
    None without any links, or without Claude Code."""
    c = cfg.raw.get("projects") or {}
    found, links = [], dict(c.get("links") or {})
    for name, link in (more or {}).items():
        links = {k: v for k, v in links.items() if str(k).lower() != name.lower()} | {name: link}
    if any(str(v).strip().lower() == "auto" for v in links.values()):  # then the user's other projects in that file are linked too
        known = {str(k).lower() for k in links}
        links |= {name: "auto" for name in published_names(root) if name.lower() not in known}
    for name, link in links.items():
        if str(link).strip().lower() == "auto":
            found.append(Project(str(name), "", auto=True))
            continue
        m = _SESSION.search(str(link))
        if m:
            found.append(Project(str(name), m.group(1)))
        else:
            print(f"[projects] {name}: that isn't a session link (claude.ai/code/session_...), so it is left out.")
    if not found or claude is None:
        return None
    return Projects(found, claude, assistant=str(cfg.raw.get("assistant_name", "Jarvis")),
                    model=str(c.get("model", "sonnet")), confirm=bool(c.get("confirm", True)),
                    report_back=bool(c.get("report_back", True)), published=PublishedLinks(root), file=file)
