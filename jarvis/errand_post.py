"""What an errand (errands.py) sends: an email or a WhatsApp, to exactly the person who was settled on, and never twice.

Claude, who works on the errand, can't send anything itself. It hands over the words, and what becomes of them is decided there. This only
finds out who somebody is, sends what may go, and puts what may not to the user in the usual way ("Shall I send it?").
"""
from __future__ import annotations

from pathlib import Path

from .actions.pc import ActionError, NotSent
from .last_moment import Leaving
from .later import Marks

APPS = {"email": "email", "whatsapp": "WhatsApp"}


class Post:
    def __init__(self, runner, marks: Marks):
        self.runner, self.marks = runner, marks

    def ways(self) -> list[str]:
        messages = getattr(self.runner, "messages", None)
        return [k for k, there in (("email", hasattr(self.runner.outlook, "compose")), ("whatsapp", getattr(messages, "whatsapp", None))) if there]

    def whom(self, kind: str, said: str) -> dict:
        """Who is meant: {"kind", "key" (what tells them from anyone else), "name", "to" (what it is sent with)}. Raises WhichOne or ActionError."""
        if kind not in self.ways():
            raise ActionError(f"I can't send {'an email' if kind == 'email' else 'a WhatsApp'} from here.")
        if kind == "email":
            address, name = self.runner.outlook.whose(said)
            return {"kind": kind, "key": address.lower(), "name": name, "to": [address, name]}
        person = self.runner.messages.whose(said)
        return {"kind": kind, "key": person["phone"] or f"@{person['whatsapp']}", "name": person["name"], "to": person}

    def answered(self, query: str) -> tuple[dict, dict]:
        """(who wrote it, the email) for one to be answered."""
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
                got = self.runner.messages.send_kept(who["to"], item["text"])
        except NotSent:
            self.marks.let_go(id)
            raise
        except Exception as e:  # it may have gone
            print(f"[errand] {e.__class__.__name__}: {e}")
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
            r.messages._check(r.messages.as_person(who["to"]), item["text"])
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
        p.leaving = p.leaving or (lambda: Leaving(who["name"], item["subject"] or item["text"], APPS[who["kind"]]))
        run, refused = p.run, p.refused

        def go():
            said = run()
            then(True)
            return said

        def no():
            then(False)
            return refused() if refused else None
        p.run, p.refused = go, no
        return p.question
