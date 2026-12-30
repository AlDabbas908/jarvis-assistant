"""The user's ChatGPT plugins, by voice: "use my Google Drive plugin to find my extended essay", "ask ChatGPT to check my Gmail".

Plugins are added in ChatGPT or Codex and come to this PC through the Codex CLI, signed in as the user. That covers the apps they
have connected (Gmail, Google Drive, GitHub...), what comes with ChatGPT, and plugins of their own. A few only work inside the
ChatGPT app. It all goes as with their Claude skills (skills.py), which this builds on: in the background, one at a time, with
questions asked aloud. Always ChatGPT, never Claude.

Reading in a connected app just happens. Before one sends, adds, changes or deletes anything, he says what it is about to do and
waits for a yes; anything else is a no, and what was said instead goes back to ChatGPT.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from types import SimpleNamespace

from . import skills as sk
from .actions.runner import confirm_reply
from .codex_backend import CodexError
from .codex_plugins import CodexPlugins
from .services import CHATGPT, asked_for
from .skills import MINUTES, Skills, spoken

PERMIT_SECONDS = 600              # how long an app waits for a yes before it counts as a no
APPS = "openai-curated"           # where the plugins of connected apps come from
KNOWN = ("Gmail", "Google Drive", "Google Calendar", "Google Contacts", "GitHub")  # said first when they are there
QUIET = {"cloud environment", "default templates", "plugin management", "pages", "pets", "sites"}  # of little use by voice, so not among the examples

SAYS = SimpleNamespace(**{k: re.compile(p.pattern.replace("skill", "plugin").replace("claude", "(?:chat ?gpt|codex)"), p.flags) for k, p in vars(sk.SAYS).items()})
SAYS.NOT_A_JOB = re.compile(r"(?:how (?:do|can|should|does|to)|why|who|when|where|should|do i|does|did|is|are|remind|message|text|play|open|quiz)\b", re.I)
SAYS.NOT_ONE = re.compile(r"\b(?:install|add|get|build|write|make|create|find|code) (?:me )?(?:a|an|some|another|new|more) (?:(?!(?:with|using|from|in|and|then)\b)[\w'-]+ ){0,3}plugins?\b|\b(?:install|uninstall|remove|update) (?:[\w'-]+ ){0,4}plugins?\b", re.I)
_FOR = re.compile(r"\bplugin (?:for|called|named) (?P<name>(?:[\w'-]+ ?){1,4})", re.I)
_JOB = re.compile(r"(?:check|search|find|look|read|get|add|put|make|create|send|save|upload|list|count|move|delete|draft|reply|share|summari[sz]e|see|tell me|show me|what|any|have i|do i have)\b", re.I)
_NO_START = re.compile(r"(?:no|nope|nah|don't|do not|stop|cancel (?:it|that)|leave it)\b", re.I)
_PLAIN_NO = re.compile(r"(?:no|nope|nah|don't|do not|stop|cancel (?:it|that)|leave it)(?:[, ]+(?:thanks|thank you|sir|please|don't|do not|do it|it|that|jarvis))*", re.I)


_ONLY_THERE = re.compile(r"(?:check|look (?:in|at|through)|search|read|find\b.{1,80}? (?:in|on|from)|what(?:'s| is) (?:new )?(?:in|on)|anything (?:new )?(?:in|on)) my (gmail|google (drive|calendar))\b", re.I)


class Plugins(Skills):
    NAME, NOUN = "plugins", "the plugins' jobs"
    ONE, SERVICE, SAYS = "plugin", CHATGPT, SAYS
    WHERE = "What they want from a connected app, such as a file in Google Drive, is to be found there and nowhere else. If you can't find it there, say so. Otherwise: "
    FIRST = "When a connected app is about to change something, the user is asked by the assistant itself, so go ahead and call the tool. If it is refused, don't try another way."

    def __init__(self, codex, **kw):
        """codex: a CodexPlugins. The rest is as for Skills."""
        super().__init__(codex, **kw)
        self._by: dict[str, dict] = {}    # full name -> what list_plugins gave
        self._reply: tuple | None = None  # (allowed, what was said instead), for the app that is waiting

    # ---------- which there are ----------
    def names(self, wait: bool = True) -> list[str]:
        """Every plugin by "where it is from:its name"."""
        if not self._by and wait or wait and time.monotonic() - self._looked >= sk.REFRESH_SECONDS:
            with self._looking:
                try:
                    there = {f"{p['from']}:{p['name'] or p['id'].partition('@')[0]}": p for p in self.claude.list_plugins()}
                    self._by, self._names, self._looked = there or self._by, list(there or self._by), time.monotonic()
                except CodexError as e:
                    print(f"[plugins] couldn't see which plugins there are: {e}")
                    if not self._by:
                        raise
        return self._names

    def apps(self) -> list[str]:
        """The ones for connected apps, best known first."""
        there = [n for n in self._names if self._by[n]["from"].startswith(APPS) and spoken(n).lower() not in QUIET]
        return sorted(there, key=lambda n: KNOWN.index(spoken(n)) if spoken(n) in KNOWN else len(KNOWN))

    def own(self) -> list[str]:
        """Connected apps, then the ones they added themselves."""
        return self.apps() + [n for n in self._names if not self._by[n]["from"].startswith("openai-")]

    def find(self, said: str) -> str:
        return super().find(said) or next((n for n in self._names if self._by[n]["id"].partition("@")[0] == "-".join(sk._words(said))), "")

    @staticmethod
    def _which(full: list[str]) -> str:
        return f"Use the user's {spoken(full[0])} plugin for this, and follow its instructions as written." if full else "Use whichever of the user's plugins fits this, and follow its instructions as written."

    # ---------- by voice ----------
    def wants(self, text: str):
        got = super().wants(text)
        return self._by_name(text) or got if got == ("start", "") else got  # "use the ChatGPT plugin for Google Drive"

    def _by_name(self, t: str):
        m = _FOR.search(t)
        words = m["name"].split() if m else []
        name = next((n for k in range(len(words), 0, -1) if (n := self.find(" ".join(words[:k])))), "")
        return ("start", name) if name else None

    def _app_in(self, t: str) -> str:
        """The connected app a request to ChatGPT is about: "check my Gmail", "find my essay in Google Drive"."""
        t = sk._tidy(t)
        if self.SAYS.NOT_A_JOB.match(t):
            return ""
        for n in self.apps():
            name = re.escape(spoken(n))
            if re.search(rf"\bmy {name}\b", t, re.I) or (_JOB.match(t) and re.search(rf"\b(?:in|on|from|to|through|using|via|with) (?:my |the )?{name}[.?!]*$", t, re.I)):
                return n
        return ""

    def about_app(self, text: str) -> bool:
        """Whether `text` is about something in a connected app, ChatGPT named or not: "check my Gmail". A plan can use the plugin."""
        return bool(self._app_in(text))

    def handle(self, text: str, about=(), may: bool | None = True) -> str | None:
        said = sk._tidy(text)
        if may and self.asking_leave():
            if _NO_START.match(said) or self._yes(said):
                self.card = None
                return self.answer(text)
        said = super().handle(text, about, may)
        if said is not None:
            return said
        service, rest = asked_for(text)
        if service != CHATGPT:
            return None
        kind, name = self.wants(re.sub(r"\bskill(s?)\b", r"plugin\1", rest, flags=re.I)) or ("", "")  # "ask ChatGPT to use my humanizer skill"
        name = name if kind == "start" else self._app_in(rest)
        return self.start(rest, about, name) if name else None

    def listed(self) -> str:
        try:
            self.names()
        except CodexError:
            return f"I couldn't reach ChatGPT to see your plugins just now, {self.user}."
        apps, own = self.apps(), [n for n in self.own() if n not in self.apps()]
        rest = [n for n in self._names if n not in apps and n not in own]
        self.card = {"title": "Your ChatGPT plugins", "text": "\n\n".join(f"### {title}\n" + "\n".join(f"- {n}" for n in dict.fromkeys(spoken(x) for x in some))
                                                                              for title, some in (("Connected apps", apps), ("Your own", own), ("With ChatGPT", rest)) if some)[:12_000]}
        some = [spoken(n) for n in (apps or own or rest)][:3]
        if not some:
            return f"I can't see any plugins on your ChatGPT account, {self.user}."
        return f"{len(self._names)} of them, {self.user}, such as {', '.join(some[:-1])}{' and ' if some[1:] else ''}{some[-1]}. Say something like: use my {some[0]} plugin, and what for."

    # ---------- a yes before anything is changed ----------
    def _permit(self) -> dict | None:
        return next((j for j in self.jobs if j.get("permit") and j["state"] == "asking"), None)

    def asking_leave(self) -> bool:
        """Whether "Shall I let it?" has just been asked."""
        with self._lock:
            return self._just_asked() and bool(self._asked[0].get("permit"))

    def _waiting(self) -> dict | None:
        """A yes only lets something through once the question about it has been said, whatever else it may be meant for."""
        asked = self._asked and self._asked[0]
        if asked and asked["state"] == "asking":
            return asked
        return next((j for j in self.jobs if j["state"] == "asking" and not j.get("permit")), None)

    def agrees(self, text: str) -> bool:
        """Whether `text` is a yes to it, however much like goodbye: "that's fine"."""
        return self.asking_leave() and self._yes(sk._tidy(text))

    @staticmethod
    def _yes(said: str) -> bool:
        return bool(sk._YES.fullmatch(said) or confirm_reply(said, asked="Shall I let it send that?") == "yes") and not sk._NO.search(said)

    def _may(self, job: dict, app: str, tool: str, details: dict) -> tuple[bool, str]:
        """Called while ChatGPT waits: put it to the user, and wait for their answer."""
        from .brain import clean_for_speech

        doing = re.sub(r"[_-]+", " ", tool).strip() or "change something"
        if self.unasked(f"{app}: {doing}\n{json.dumps(details, ensure_ascii=False)}", job.get("said") or []):
            return True, ""
        shown = {str(k).replace("_", " "): v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in details.items() if v not in (None, "", [], {})}
        short = [f"{k}: {v}" for k, v in shown.items() if len(v) <= 80 and not re.search(r"\bids?$", k, re.I) and not re.search(r"https?:|[\w-]{25,}", v)][:4]
        with self._lock:
            if job not in self.jobs or self._closing:
                return False, ""
            self._reply = None
            job.update(state="asking", permit=True, told=False, details="\n".join(f"- **{k}**: {v}" for k, v in shown.items())[:sk.SHOWN], files=[],
                       question=clean_for_speech(f"{app} wants to {doing}" + (f", {', '.join(short)}" if short else "") + ". Shall I let it?")[:600])
            self._save()
        try:
            self.tell()  # now, if he can be heard; else as soon as he can (watch)
        except Exception as e:
            print(f"[plugins] {e.__class__.__name__}: {e}")
        until = time.monotonic() + PERMIT_SECONDS
        while time.monotonic() < until and not self._closing and self._reply is None and job in self.jobs:
            time.sleep(0.1)
        with self._lock:
            reply, self._reply = self._reply or (False, ""), None
            if self._asked and self._asked[0] is job:
                self._asked = None
            self._ask_rest(job)
            if job in self.jobs:
                job.update(state="running", permit=False, question="", details="")
                self._save()
        return reply

    def answers(self, text: str) -> str | None:
        return None if self._permit() and re.match(r"(?:what|who|when|where|why|how|which|is|are|does|did)\b", sk._tidy(text), re.I) else super().answers(text)

    def answer(self, text: str, words: str = "") -> str:
        with self._lock:
            job = self._permit()
            if not job or self._waiting() is not job:  # a yes to another question lets nothing through
                return super().answer(text, words)
            said = sk._tidy(text)
            m = self.SAYS.ANSWER.fullmatch(said)
            said = m["answer"] if m else said
            yes = self._yes(said)
            self._reply, self._asked = (yes, "" if yes or _PLAIN_NO.fullmatch(said) else said), None
        return f"Very good, {self.user}." if yes else f"I won't let it do that, {self.user}." if not self._reply[1] else f"Not like that, then, {self.user}. I'll pass that on."

    # ---------- the work ----------
    def _tell(self, job: dict) -> str:
        said = super()._tell(job)
        return sk._upper(job["question"]) if job["state"] == "asking" and job.get("permit") else said

    def resume(self):
        with self._lock:
            for j in self.jobs:
                if j.pop("permit", False):
                    j["state"] = "running"  # what was waiting for the answer is gone
        super().resume()

    def _ask(self, job: dict, prompt: str, session: str, carry_on: bool) -> dict:
        def on_thread(thread: str):
            with self._lock:
                job["session"] = thread
                self._save()
        return self.claude.work(prompt, folder=Path(job["folder"]), model=self.model, effort=self.effort, timeout=60 * self.minutes, schema=sk.SCHEMA,
                                use=self._by.get(job["name"]), thread=session if carry_on else "", on_thread=on_thread, on_start=self._stopper(job),
                                may=lambda *a: self._may(job, *a))

    def brief(self) -> str:
        """For the planner: which there are, by name."""
        if not self._names:
            return "The user has ChatGPT plugins, for apps connected to their ChatGPT and more." + self._question()
        own = [spoken(n) for n in self.own() if n not in self.apps()]
        return f"The user's ChatGPT plugins, for apps connected to it: {', '.join(spoken(n) for n in self.apps())}." + (f" Their own ones: {', '.join(own)}." if own else "") + self._question()


def needs_chatgpt(text: str) -> str:
    """The app that only ChatGPT's plugins reach which a request is about, "Gmail" of "check my Gmail", for whoever has only Claude. Else ""."""
    said = sk._tidy(text)
    found = _ONLY_THERE.search(said)
    return "" if not found or Plugins.SAYS.NOT_A_JOB.match(said) else "Gmail" if found[1].lower() == "gmail" else "Google " + found[2].title()


def make_plugins(cfg, services, opener=None, highlighted=lambda: "") -> Plugins | None:
    """From config.yaml's `plugins:` section; on when it's missing. None when switched off."""
    c = cfg.raw.get("plugins") or {}
    if not c.get("enabled", True) or not cfg.codex.get("enabled", True):
        return None
    workspace = cfg.path(cfg.codex.get("workspace", "./workspace"))
    model = str(c.get("model") or "gpt-6.2-sol")
    return Plugins(CodexPlugins(command=str(cfg.codex.get("command", "codex"))), folder=workspace / "plugins", path=workspace / ".jarvis_plugins.json",
                   user=cfg.raw.get("user_name", "sir"), model=model, effort=str(c.get("effort", "medium")), minutes=int(c.get("minutes", MINUTES)),
                   used=lambda: services.used(CHATGPT, model), opener=opener, highlighted=highlighted)
