"""What an errand (errands.py) sends: an email or a WhatsApp, to exactly the person who was settled on, and never twice.

Claude, who works on the errand, can't send anything itself. It hands over the words, and what becomes of them is decided there. This only
finds out who somebody is, sends what may go, and puts what may not to the user in the usual way ("Shall I send it?").
"""
from __future__ import annotations

from pathlib import Path

from .actions.pc import ActionError, NotSent, WhichOne
from .last_moment import Leaving
from .later import Marks
from .messages import Messages
from .second_look import Going
from .whatsapp_files import PartlyGone, send_with

APPS = {"email": "email", "whatsapp": "WhatsApp"}


class _WithFiles(Messages):
    """The usual way to message someone, with files that go along with the words."""
    can_wait = False

    def __init__(self, through: Messages, files: list[str]):
        super().__init__(through.runner, through.contacts, _Carries(through.whatsapp, files), None, through.default)
        self.through, self.files, self.names = through, files, " and ".join(Path(f).name for f in files)
        self.asks_first, self.went = through.asks_first, through.went

    def quoted(self, text: str) -> str:
        return f"{self.through.quoted(text)} With {self.names}."

    def _ask(self, question, run, about="", **more):
        return super()._ask(question, run, about=f"{about}\nWith it go the files {self.names}, which a message action can't carry." if about else "", **more)

    def _going(self, app, person, shown, text):
        who = tuple(dict.fromkeys(n for n in (shown, person.name, person.whatsapp) if n))
        return Going("WhatsApp", who, str(text), "", tuple(self.files), tuple(Path(f).name for f in self.files), asked=self.runner.heard)

    def _did(self, who: str, app: str, gone: bool):
        self.through.sent_to, self.through.sent_at = self.sent_to, self.sent_at  # for "did it arrive?"
        self.through._did(who, app, gone)


class _Carries:
    def __init__(self, whatsapp, files):
        self._whatsapp, self._files = whatsapp, files

    def __getattr__(self, name):
        return getattr(self._whatsapp, name)

    def send(self, phone: str, text: str) -> str:
        return send_with(self._whatsapp, phone, "", text, self._files)

    def send_to(self, name: str, text: str, still=None, *, direct="") -> str:
        return send_with(self._whatsapp, "", name, text, self._files, still, direct=direct)


def same_chat(one: dict, other: dict) -> bool:
    """Whether two people `whom` told apart by name alone can be one: not if both have a chat of their own. It isn't always known."""
    a, b = (w["to"].get("chat_id") if isinstance(w.get("to"), dict) else "" for w in (one, other))
    return not a or not b or a == b


class Post:
    def __init__(self, runner, marks: Marks):
        self.runner, self.marks = runner, marks

    def ways(self) -> list[str]:
        messages = getattr(self.runner, "messages", None)
        email = hasattr(self.runner.outlook, "compose") and not getattr(self.runner.outlook, "apple", None)
        return [k for k, there in (("email", email), ("whatsapp", getattr(messages, "whatsapp", None))) if there]

    def whom(self, kind: str, said: str) -> dict:
        """Who is meant: {"kind", "key" (what tells them from anyone else), "name", "to" (what it is sent with)}. Raises WhichOne or ActionError."""
        if kind not in self.ways():
            raise ActionError(f"I can't send {'an email' if kind == 'email' else 'a WhatsApp'} from here.")
        if kind == "email":
            try:
                address, name = self.runner.outlook.whose(said)
            except WhichOne as e:
                i = self.runner.right_names.told(said, [n for _, n in e.people], email=True)
                if i is None:
                    raise
                address, name = e.people[i]
            return {"kind": kind, "key": address.lower(), "name": name, "to": [address, name]}
        person = self.runner.messages.whose(said)
        return {"kind": kind, "key": person["phone"] or f"@{person['whatsapp']}", "name": person["name"], "to": person}

    def answered(self, query: str) -> tuple[dict, dict]:
        """(who wrote it, the email) for one to be answered."""
        if getattr(self.runner.outlook, "apple", None):
            raise ActionError("Ask me directly to reply in Mail.")
        mail = self.runner.outlook.newest_email(query)
        if not mail or not mail.get("address"):
            raise ActionError(f"There is no email that fits {query}.")
        return {"kind": "email", "key": mail["address"].lower(), "name": mail["sender"], "to": [mail["address"], mail["sender"]]}, mail

    def send(self, id: str, item: dict, request: str) -> str:
        """Send it, once: "sent", "waiting" (it goes when there is a connection), "failed" or "" (it can't be told). Raises NotSent when nothing has gone."""
        if not self.marks.take(id):
            raise ActionError("That was sent already, or may have been. It isn't sent twice.")
        who = item["whom"]
        try:
            if who["kind"] == "email":
                body = self.runner.signer.sign(item["text"], who["name"], request)
                try:
                    kept = self.runner.outlook.compose(who["to"], item["subject"], body, item["files"], item.get("reply_to", ""))
                except ActionError as e:
                    raise NotSent(str(e), again=False) from e
                got = self.runner.outlook.send_kept(kept)
            else:
                got = self.runner.messages.send_kept(who["to"], item["text"], files=item["files"]) if item["files"] else self.runner.messages.send_kept(who["to"], item["text"])
        except NotSent:
            self.marks.let_go(id)
            raise
        except Exception as e:  # it may have gone
            print(f"[errand] {e.__class__.__name__}: {e}")
            if isinstance(e, PartlyGone):
                item["partly"] = str(e)  # which of it went
            got = ""
        self.marks.put(id, "sent")
        got = "sent" if got in ("sent", "read", "delivered") else got
        if got in ("sent", "waiting"):
            self.runner.deeds.did(f"sent {who['name']} {'an email' if who['kind'] == 'email' else 'a WhatsApp message'}", why="it has gone, though I can write another to put it right", alone=True)
        return got

    def offer(self, item: dict, request: str, then) -> str:
        """Put it to the user like anything else they have him write, so they can see it, change it or send it. then(whether it went) comes after. What to say."""
        r, who = self.runner, item["whom"]
        if who["kind"] == "whatsapp":
            through = _WithFiles(r.messages, item["files"]) if item["files"] else r.messages
            through._check(r.messages.as_person(who["to"]), item["text"])
            r._paths.update((Path(f).name, f) for f in item["files"])
        else:
            body = r.signer.sign(item["text"], who["name"], request)
            if item.get("reply_to"):
                r.outlook.reply("", body, id=item["reply_to"])
            else:
                r.outlook.draft(who["to"][0], item["subject"], body)
            if item["files"]:
                if not hasattr(r.outlook, "attach"):
                    r.outlook.discard_draft()
                    raise ActionError(f"The email to {who['name']} is in what I made, but I can't attach a file from here, so that one is yours to send.")
                r.outlook.attach(item["files"])
                r._paths.update((Path(f).name, f) for f in item["files"])
            r._wrote(f"To: {who['name']}\nSubject: {item['subject']}\n\n{body}")
            on = f", with {' and '.join(Path(f).name for f in item['files'])} attached" if item["files"] else ""
            about = "Your reply" if item.get("reply_to") else "The email"
            r._maybe_send(f"{about} to {who['name']}{', about ' + item['subject'] if item['subject'] else ''}{on}. Shall I send it?")
        p = r.pending
        if p is None:
            raise ActionError("I couldn't get it ready.")
        p.plain = False  # it comes from the job, whatever the user is asking for just now (always_allow.py)
        if "part" in item:  # on a reviewed list, even a usual recipient needs their own yes
            p.allow = ""
        p.leaving = p.leaving or (lambda: Leaving(who["name"], item["subject"] or item["text"], APPS[who["kind"]]))
        refused = p.refused

        def sends(run):
            def go():
                try:
                    said = run()
                except ActionError as e:
                    if isinstance(e.__cause__, PartlyGone):  # it isn't offered again
                        item["partly"] = str(e.__cause__)
                        then("part" not in item)  # a reviewed job must stop on a partial send
                    raise
                if r.pending is not None and r.pending is not p and r.pending.run:  # nothing has gone: WhatsApp has to be linked first, and then it goes
                    if "part" in item:
                        r.pending.allow = ""
                    r.pending.run, r.pending.refused = sends(r.pending.run), no
                    return said
                then(True)
                return said
            return go

        def no():
            then(False)
            return refused() if refused else None
        p.run, p.refused = sends(p.run), no
        return p.question
