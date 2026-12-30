"""The page of one longer job: its steps, what happened, its files, and a line to tell it something. "Show me the economics IA", or a click on
its light (hud/static/helpers.js). The page draws it with hud/static/thread.js.

The job stays with errands.py, which writes down what happened on it (`Errands.wrote`). A page only shows it, and what is typed or pressed there
goes the same way as when it is said. Nothing is sent from here: a message that waits still gets its own question and a yes.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from . import proof
from .conversation import cut, hidden, shown
from .pdf_work import identity

KEY = "thread"
DRAWN = 0.35  # seconds between two drawings, at the least
MOST_TYPED = 6000  # letters of an answer, as the page allows
STATES = {"waiting": "Waiting for its turn", "running": "Working", "asking": "Needs you", "paused": "Paused", "cloud": "In the cloud", "done": "Finished", "failed": "Not finished"}
PUT_OFF = {"limit": "Waiting for your {} plan", "offline": "Waiting for the internet", "trouble": "Trying again soon"}


def file_id(path):
    try:
        return identity(Path(path))
    except (ValueError, OSError):
        return ""


class ThreadPage:
    def __init__(self, errands, stage=lambda: None):
        self.errands, self.stage = errands, stage
        self.at = ""        # the id of the job that is on it
        self._drawn = ""
        self._due = threading.Event()  # a drawing is on its way
        errands.page = self

    # ---------- what is on it ----------
    def picture(self, job: dict) -> dict:
        e = self.errands
        with e._lock:
            question = e._open_question(job)
            state, parts = job["state"], job["parts"]
            files = e.results(job)
            now = next((p for p in parts if p["state"] == "doing"), None)
            status = PUT_OFF.get(job.get("put_off"), "").format(e._whose(job)) if state == "waiting" else ""
            status = status or (f"Starts {e._until(job)}" if state == "waiting" and e._for_later(job) else STATES[state])
            data = {"id": job["id"], "state": state, "status": status[:1].upper() + status[1:],
                    "now": now["what"] if now else "Checking it over" if state == "running" and all(proof.checked(p) or p["state"] not in ("todo", "doing") for p in parts) else "",
                    "steps": [{"what": p["what"], "state": p["state"], "note": p.get("note") or ""} for p in parts],
                    "log": [{"at": datetime.fromisoformat(r["at"]).strftime("%H:%M"), "what": r["what"], "yours": r["yours"]} for r in reversed(job.get("log") or [])],
                    "lately": [{"at": n["at"], "what": hidden(n["what"], "")} for n in reversed((job.get("_now") or [])[-4:])] if state == "running" else [],
                    "files": [Path(f).name for f in files], "fileIds": [file_id(f) for f in files], "where": e._in(job), "said": hidden(str(job.get("say") or ""), "")[:900] if state in ("done", "failed") else "",
                    "waiting": [{"to": t["whom"]["name"], "how": "Email" if t["whom"]["kind"] == "email" else "WhatsApp", "about": t.get("subject") or t["text"][:80]} for t in job["tray"] if t["state"] == "kept"],
                    "question": {"id": question["id"], "q": question["q"]} if question else None}
        return json.loads(shown(json.dumps(data, ensure_ascii=False)))

    def _card(self, job: dict) -> dict:
        p = self.picture(job)
        text = [f"{p['status']}.", "Steps:", *(f"- [{s['state']}] {s['what']}{': ' + s['note'] if s['note'] else ''}" for s in p["steps"]), *(["Files: " + ", ".join(p["files"])] if p["files"] else [])]
        title = shown(job["title"])
        return {"title": title[:1].upper() + title[1:], "text": cut("\n".join(text), 8000), "thread": p}

    def show(self, job: dict) -> str | None:
        """What to say with it up, or None without a display."""
        stage, e = self.stage(), self.errands
        if stage is None:
            return None
        if (missions := e._mission(job)) and (m := missions._get(job["by"])):
            return missions.show(m)  # that one has a board of its own
        self.at, card = job["id"], self._card(job)
        self._drawn = json.dumps(card, sort_keys=True)
        stage.paper_away()
        stage.put_up(card["title"], card["text"], kind="thread", key=KEY, by="user", thread=card["thread"], private=True, web=True)
        return f"{card['title']}, {e.user}."

    def up(self) -> bool:
        s = self.stage()
        return bool(s and self.at and "card" in s.open and s.card and s.card.get("key") == KEY)

    # ---------- kept up to date ----------
    def changed(self):
        """Something about a job is different. Called with the jobs locked, so the drawing is done on a thread of its own."""
        if self.at and not self._due.is_set():
            self._due.set()
            threading.Thread(target=self._soon, name="thread-page", daemon=True).start()

    def _soon(self):
        time.sleep(DRAWN)
        self._due.clear()  # before it is read: what changes from here on is another drawing
        try:
            self.refresh()
        except Exception as e:
            print(f"[thread] {e.__class__.__name__}: {e}")

    def refresh(self):
        stage = self.stage()
        if not stage or not self.at:
            return
        job = self._job(self.at)
        if not job:  # stopped, or forgotten: there is nothing more to see
            self.at = ""
            return stage.forget_card(KEY)
        card = self._card(job)
        drawn = json.dumps(card, sort_keys=True)
        if drawn != self._drawn:
            self._drawn = drawn
            stage.renew(KEY, **card)

    def _job(self, id: str) -> dict | None:
        with self.errands._lock:
            return next((j for j in self.errands.jobs if j["id"] == id), None)

    # ---------- what is typed or pressed there ----------
    def from_page(self, sent: dict) -> dict:
        """do: show (by the light's id), say, pause, resume, stop, open."""
        e, do, id = self.errands, sent.get("do"), sent.get("id")
        if not isinstance(id, str) or getattr(getattr(getattr(e, "brain", None), "guest", None), "on", False):
            return {"ok": False}
        if do == "show":
            with e._lock:
                job = next((j for j in e.jobs if j.get("_helper") == id), None)
            return {"ok": bool(job and self.show(job))}
        job = self._job(id)
        if not job:
            return {"ok": False, "said": "That job isn't there any more."}
        if do == "say":
            text = " ".join(str(sent.get("text") or "").split())[:MOST_TYPED]
            if not text or job["state"] in ("done", "failed"):
                return {"ok": False}
            with e._lock:
                question = e._open_question(job)
                if (asked := sent.get("question")) and (not question or question["id"] != asked):
                    return {"ok": False, "said": "That question has been answered already."}
                return {"ok": True, "said": e._answered(job, question, text) if asked else e.change(job, text)}
        if do in ("pause", "resume"):
            if job["state"] not in (("running", "waiting", "asking") if do == "pause" else ("paused",)):
                return {"ok": False}
            return {"ok": True, "said": e.pause(job) if do == "pause" else e.carry_on(job)}
        if do == "stop":
            if sent.get("confirmed") is not True or job["state"] in ("done", "failed"):
                return {"ok": False}
            return {"ok": True, "said": e.stop(job)}
        if do == "open" and type(sent.get("n")) is int and 0 <= sent["n"] < len(files := e.results(job)):
            file = files[sent["n"]]
            if self.at == id or "fileId" in sent:
                if not sent.get("fileId") or file_id(file) != sent["fileId"]:
                    return {"ok": False, "said": "That file changed. Please check the list again."}
            return {"ok": e.open_file(file)}
        return {"ok": False}
