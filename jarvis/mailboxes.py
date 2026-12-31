"""Choose a mailbox for an email action, without replacing Outlook's calendar or borrowing its drafts."""
from __future__ import annotations

import re
import time
from dataclasses import replace

from .actions.outlook import Outlook, _setup_problem
from .actions.pc import ActionError, WhichOne
from .conversation import hidden, unkept
from .gmail_web import ChooseAccount, Gmail, UNSURE
from . import slow_internet
from .last_moment import Leaving
from .phone_outbox import private_question
from .second_look import Going
from .web_mail import OnTheWeb

_GMAIL = re.compile(r"(?<![\w@.])gmail\b", re.I)
_OUTLOOK = re.compile(r"(?<![\w@.])outlook\b", re.I)
_VIA = re.compile(r"\s+(?:in|via|through|using|on|from) (?:my )?(gmail|outlook)$", re.I)
_FROM = re.compile(r"(find|read|show me) (?:the |an? |my )?(?:latest )?(?:e-?mail|mail|gmail) from ([\w'.@-]+(?: [\w'.-]+){0,2}?) about ([\w '.-]+)", re.I)
_WRITE = re.compile(r"(?:write|draft)(?: (?:an? )?(?:email|gmail))? to ([\w.@+-]+(?: [\w'.-]+){0,2}) (?:that|saying) (.+)", re.I)
_REPLY = re.compile(r"reply(?: to (?:the )?(?:(?:email|gmail) from )?([\w'.@-]+(?: [\w'.-]+){0,2}?))? (?:that|saying) (.+)", re.I)
_OTHER = re.compile(r"\b(?:whats ?app|discord|messenger|telegram|sms|iMessage|text message|attach\w*|forward|reply all)\b", re.I)
_ONLY = "In Gmail I can check, search, read, write to one person or reply to the sender. I've left that alone."


def _source(said):
    """The mailbox they named, ignoring addresses and the words they dictate."""
    via = _VIA.search(said)
    if via:
        return via[1].lower()
    request = re.split(r"\s+(?:that|saying)\s+", said, maxsplit=1, flags=re.I)[0]
    return "gmail" if _GMAIL.search(request) else "outlook" if _OUTLOOK.search(request) else ""


class Mailboxes:
    def __init__(self, runner, gmail: Gmail):
        self.runner, self.gmail = runner, gmail
        if gmail:
            gmail.uncertain = lambda check: slow_internet.unsure(runner, "Sent in Gmail", check) or UNSURE

    @property
    def outlook(self):
        return self.runner.outlook

    def has_outlook(self):
        ol = self.outlook
        if isinstance(ol, OnTheWeb):
            web = getattr(ol, "web", ol.mail)
            if web and (web._kind() or web._asked_to_sign_in):
                return True
            # Apple Mail, on a Mac, comes after a Gmail they already use with him.
            return bool(getattr(ol, "apple", None)) and not self.gmail.set_up and not self.plugin()
        return ol is not None and (not isinstance(ol, Outlook) or _setup_problem() is None)

    def plugin(self):
        plugins = self.runner.plugins
        return plugins.find("Gmail") if plugins and plugins.about_app("check my Gmail") else ""

    def asked(self, text):
        """Only simple, complete requests. Keep 'open Gmail', reminders and cross-app requests with their owners."""
        from .actions.runner import Action, tidy

        said = tidy(text)
        source = _source(said)
        said = _VIA.sub("", said)
        if re.search(r"\b(?:and then|then|plugin)\b", said, re.I):
            return None
        if re.fullmatch(r"(?:check|read|look in) (?:my )?(?:gmail|outlook|email|inbox|mail)|(?:any new mail|what's new) in (?:my )?gmail", said, re.I):
            a = Action("email_unread", count=5)
        elif m := _FROM.fullmatch(said):
            a = Action("email_read" if m[1].lower() == "read" else "email_search", f"{m[2]} about {m[3]}", text="inbox")
        elif m := re.fullmatch(r"(?:search|check|look in) (?:my )?gmail for (.+)", said, re.I):
            a = Action("email_search", m[1], text="inbox")
        elif m := re.fullmatch(r"read (?:me )?(?:the |my )?(?:latest |newest )?(?:gmail|email|mail)(?: from (.+))?", said, re.I):
            a = Action("email_read", m[1] or "")
        elif _OTHER.search(said):
            return None
        elif m := _WRITE.fullmatch(said):
            a = Action("email_draft", to=m[1], subject="Message", text=m[2])
        elif (source or self.gmail.recently_read) and (m := _REPLY.fullmatch(said)):
            a = Action("email_reply", "" if m[1] in ("it", "that", None) else m[1], text=m[2])
        else:
            return None
        if not source and self.outlook is not None and (not self.gmail.set_up or self.has_outlook()):
            if not (a.tool == "email_reply" and not a.target and self.gmail.recently_read):
                return None
        a.mailbox = source
        return [a]

    def named(self, a):
        """The mailbox this request names: "gmail", "outlook" or ""."""
        return a.mailbox or _source(self.runner.heard)

    def use_gmail(self, a):
        """The plugin gets first refusal on Gmail. A configured Outlook remains the default for 'my email'."""
        if not a.tool.startswith("email_") or a.tool == "email_alerts":
            return False
        if a.mailbox == "gmail_alert" and a.tool == "email_read":
            return True
        source = self.named(a)
        if source:
            return source == "gmail"
        if a.tool in ("email_send", "email_status", "email_show"):
            if getattr(self.outlook, "has_draft", False):
                return False
            if self.gmail.draft or self.gmail.just_sent():
                return True
        if a.tool == "email_reply" and not a.target and self.gmail.recently_read:
            return True
        return not self.has_outlook() and (self.gmail.set_up or not self.outlook or bool(self.plugin()))

    def _choose(self, question, choices, run):
        """Give a numbered choice through the ordinary pending question. A plain yes can't select one."""
        runner = self.runner
        question = unkept(question)
        runner._ask(hidden(question), lambda: "")
        runner.bind_message()
        private_question(runner.pending, question)

        def pick(text):
            said = re.sub(r"^(?:the |number )| one$|[.?!]+$", "", text.strip().lower())
            for i, (address, choice) in enumerate(choices):
                if said in (address.lower(), str(i + 1), ("first", "second", "third")[i], ("one", "two", "three")[i]):
                    return lambda: run(choice)[1]
            return None
        runner.pending.needs, runner.pending.answer = True, pick
        return "ask", question

    def _confirm(self, draft):
        r = self.runner
        if not draft:
            return "data", self.gmail.status()
        question = r._ask(draft.question(), lambda: self.gmail.send(draft), sending=True, about="the Gmail draft",
                          leaving=lambda: Leaving(draft.to, draft.subject, "email"),
                          going=Going("email", (draft.to,), draft.body, draft.subject, asked=r.heard))
        # As for suggested replies, only the user hears the whole question.
        question = unkept(question.removesuffix(" Shall I send it?")) + " Shall I send it?"
        r.pending.question = hidden(question)
        r.bind_message()
        private_question(r.pending, question)
        r.pending.whole = question
        r.pending.refused = lambda: "Understood. I've kept that Gmail draft here, unsent."
        return "ask", question

    def act(self, a, chosen=None):
        r, g = self.runner, self.gmail
        r.emailed_at = time.time()
        if a.tool == "email_read" and a.mailbox == "gmail_alert":
            alert = getattr(r.mail_alerts, "gmail", None)
            if not alert or not r.mail_alerts.just_told() or not g.selected or alert[0] != g.selected.account:
                raise ActionError("Check Gmail first so I can tell which account to use.")
            return "data", g.read(alert[1], g.selected)
        local_draft = (g.draft or g.just_sent()) and a.tool in ("email_show", "email_send", "email_status")
        if not chosen and not local_draft and (app := self.plugin()):
            return "data", r.plugins.start(r.heard, name=app)
        try:
            if a.tool == "email_unread":
                return "data", g.unread(a.count or 5, chosen)
            if a.tool == "email_search":
                return "data", g.search(a.target, a.count or 5, a.text, chosen)
            if a.tool == "email_read":
                return "data", g.read(a.target, chosen)
            if a.tool == "email_status":
                return "data", g.status()
            if a.tool in ("email_send", "email_show"):
                return self._confirm(g.draft)
            if a.tool not in ("email_draft", "email_reply") or a.files or a.count or _OTHER.search(r.heard):
                raise ActionError(_ONLY)
            if re.search(r"\d{4}-\d\d-\d\d", a.target if a.tool == "email_draft" else a.subject):
                raise ActionError("I can't schedule Gmail. I've left it unsent.")
            body = r._signed(a, r.redoing)
            return self._confirm(g.prepare(a.to, a.subject, body, chosen, reply=a.target if a.tool == "email_reply" else None))
        except ChooseAccount as choice:
            accounts = [(c.account, c) for c in choice.accounts]
            names = " or ".join(name for name, _ in accounts)
            return self._choose(f"Which Gmail account, {names}?", accounts, lambda owner: self.act(a, owner))
        except WhichOne as choice:
            i = r.right_names.told(choice.name, [name for _, name in choice.people], email=True)
            if i is not None:
                return self.act(replace(a, to=choice.people[i][0]), chosen or g.selected)
            people = [(address, address) for address, _ in choice.people[:3]]
            owner = chosen or g.selected
            return self._choose(str(choice), people, lambda to: self.act(replace(a, to=to), owner))

    @property
    def has_calendar(self):
        return self.outlook is not None and getattr(self.outlook, "has_calendar", True)

    def events(self, *args, **kw):
        return self.outlook.events(*args, **kw)

    def unread_since(self, since, most=40, launch=True):
        """No sign-in windows, account guessing or plugin jobs on the watcher's thread."""
        if not self.gmail.set_up:
            return self.outlook.unread_since(since, most, launch) if self.outlook else None
        gmail = self.gmail.unread_since(since, most, launch)
        if not self.has_outlook():
            return gmail
        outlook = self.outlook.unread_since(since, most, launch)
        if outlook is None:
            return gmail
        return sorted(outlook + (gmail or []), key=lambda m: m["at"], reverse=True)[:most]
