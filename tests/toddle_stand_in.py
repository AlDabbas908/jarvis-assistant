"""A stand-in for Toddle that keeps what is done to it, for handing in and marks: Site is a web server with the shape of the real
site for a real Chrome, and FakeToddle answers in Python where the browser isn't what is tested."""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jarvis.own_chrome import PageError

PAGE = Path(__file__).with_name("toddle_site.html")
WRITES = ("signS3URL", "createAttachmentGroups", "deleteAttachmentGroups", "editStudentAssignmentSubmission")


def row(title, course="DP2 - B6 - Economics HL/SL (A.B)- 2027", due="2027-01-10T20:59:00.000Z", *, id="", state="SUBMISSION_PENDING", done=False, **more):
    id = id or title.lower().replace(" ", "-")
    return {"kind": "work", "id": f"s-{id}", "assignment": id, "state": state, "title": title, "due": due, "course": course, "takes": True, "marked": False, "shared": False,
            "talk": f"t-{id}", "unread": 0, "done": done, **more}


def details(r, **more):
    return {"id": r["assignment"], "title": r["title"], "course": r["course"], "program": "p", "due": r["due"], "closes": None, "state": "PUBLISHED", "gone": False, "takes": True, "similarity": False,
            "type": "", "special": False, "mine": r["id"], "locked": False, "talk": r["talk"], "marked": r["marked"], "shared": r["shared"], "marked_at": None, "submission": f"sub-{r['assignment']}",
            "response": "", "status": "DRAFT", "in": False, "late": False, "at": None, "files": [], "given": [], "remarks": [], **more}


class FakeToddle:
    """on_page as in toddle.py, with a page that knows only what hand_in.py and marks.py ask. fail: the step at which handing in goes wrong."""
    site, far, connected = "http://stand-in", None, True

    def __init__(self, *rows, **about):
        self.rows, self.ones = list(rows), {r["assignment"]: details(r) for r in rows}
        for name, more in about.items():
            self.ones[name.replace("_", "-")].update(more)
        self.talk, self.fail, self.lost, self.wants_agreement, self.shows = {}, "", False, False, True
        self.went, self.steps, self.cleaned, self.visits, self.told, self.partly = [], {"step": "", "failed": ""}, 0, 0, [], []
        self.chrome = self
        self.opened = []

    def open(self, url="", sign_in=False):
        self.opened.append(url)

    def handed_in(self, id):
        self.told.append(id)

    def on_page(self, do, need, **how):
        self.visits += 1
        if isinstance(self.fail, Exception):
            raise self.fail
        return do(self)

    def call(self, method, **params):
        if method == "DOM.setFileInputFiles":
            self.file = params["files"]
        return {"result": {"objectId": "1"}}

    def eval(self, code):
        def given(name):
            return json.loads(code[len(name) + 1:-1])
        if code.startswith("window.__jarvis.work("):
            return json.loads(json.dumps({"rows": self.rows, "failed": self.partly, "queries": {}}))
        if code.startswith("window.__jarvis.one("):
            return json.loads(json.dumps(self.ones[given("window.__jarvis.one")]))
        if code.startswith("window.__jarvis.talk("):
            return json.loads(json.dumps(self.talk.get(given("window.__jarvis.talk"), [])))
        if ".agreement(" in code:
            return self.wants_agreement
        if ".go(" in code:
            return self._go(given("window.__jarvisHandIn.go"))
        if code.endswith(".at") or code.endswith(".stop()"):
            return self.steps
        if code.endswith(".clean()"):
            self.cleaned += 1
        return True

    def _go(self, want):
        self.went.append(want)
        one = next(o for o in self.ones.values() if o["submission"] == want["submission"])
        if self.fail == "gone":
            raise PageError("the page went away")
        self.steps = {"step": self.fail or "done", "failed": "no" if self.fail else "", "refused": self.fail == "submitting" and not self.lost}
        if not self.fail or self.lost:
            if want.get("name"):
                one["files"].append({"group": "g", "name": want["name"].rsplit(".", 1)[0], "type": "FILE"})
            one.update({"in": self.shows, "at": "2026-12-24T18:00:00.000Z", "status": "SUBMITTED"})
        return True


class Site:
    """The web server. `sent` is every call that was made to it, `files` what was uploaded."""

    def __init__(self):
        self.sent, self.files, self.fail, self.lose, self.slow = [], {}, "", False, None
        self.work = {"id": "a1", "contentType": "", "deadline": "2027-01-10T20:59:00.000Z", "isStudentSubmissionEnabled": True, "isSimilarityCheckEnabled": True,
                     "course": {"title": "DP2 - B6 - Economics HL/SL (A.B)- 2027"}, "curriculumProgram": {"id": "p"}, "state": {"state": "PUBLISHED"},
                     "content": {"title": {"value": "IA commentary"}, "assessmentTools": {"edges": [{"node": {"id": "tool", "assessmentToolItem": {"id": "item", "criteria": [
                         {"id": "r1", "label": "Diagrams"}, {"id": "c1", "label": "2"}]}}}]}},
                     "assignedStudents": [{"id": "s1", "isEvaluated": False, "isSharedWithStudent": False, "conversation": {"id": "talk"}, "evaluatedAt": None, "toolResponses": [], "elementRemarks": [],
                                           "submission": {"id": "sub1", "status": "DRAFT", "statusV2": "SUBMISSION_PENDING", "response": "", "submittedAt": None, "attachmentGroups": []}}]}
        self.messages = []
        site = self

        class Handler(BaseHTTPRequestHandler):
            def say(self, code, body, kind="application/json"):
                self.send_response(code); self.send_header("content-type", kind); self.send_header("content-length", str(len(body))); self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.say(200, PAGE.read_bytes() if self.path == "/" else b"User-agent: *", "text/html" if self.path == "/" else "text/plain")

            def do_PUT(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                site.sent.append(("PUT", {k: self.headers[k] for k in ("content-type", "x-amz-tagging", "if-none-match")}))
                if site.slow:
                    site.slow.wait(10)
                if site.fail == "PUT":
                    return self.say(403, b"")
                site.files[self.path] = body
                self.say(200, b"")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                op, v = body["operationName"], body["variables"]
                site.sent.append((op, v, body["query"]))
                if site.fail == op:
                    return self.say(200, json.dumps({"errors": [{"message": "no"}], "data": None}).encode())
                got = site.answer(op, v)
                if site.lose and op == "editStudentAssignmentSubmission":
                    return self.say(502, b"<html>")
                self.say(200, json.dumps({"data": got}).encode())

            def log_message(self, *a): pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()

    def ops(self):
        return [s[0] for s in self.sent if s[0] in ("PUT", *WRITES)]

    def answer(self, op, v):
        mine = self.work["assignedStudents"][0]
        s = mine["submission"]
        if op == "getUserCourses":
            return {"node": {"courses": [{"id": "c1", "title": self.work["course"]["title"], "academicYears": [{"id": "y", "isCurrentAcademicYear": True}]}]}}
        if op == "getStudentTasks":
            done = s["status"] == "SUBMITTED"
            here = v["filters"]["completionStatus"] == "COMPLETED" if done else v["filters"].get("status") == "UPCOMING"
            item = {**mine, "assignment": {**self.work}, "conversation": {"id": "talk", "unreadMessageCount": len(self.messages)}}
            return {"node": {"tasks": {"edges": [{"item": item}] if here else [], "pageInfo": {"hasNextPage": False}}}}
        if op == "getAssignmentDetails":
            return {"node": self.work}
        if op == "getConversations":
            return {"node": {"messages": {"edges": [{"node": m} for m in self.messages]}}}
        if op == "getIsTurnitinEulaRequired":
            return {"integration": {"isTurnitinEulaRequired": False}}
        if op == "signS3URL":
            return {"platform": {"signS3URLV2": {"uploadURL": f"{self.url}/up/1", "displayURL": f"{self.url}/show/1", "tag": "scan=yes", "enforceIfNoneMatch": True}}}
        if op == "createAttachmentGroups":
            made = [{"id": f"g{len(self.sent)}", "attachments": i["attachments"]} for i in v["input"]]
            s["attachmentGroups"] += made
            return {"platform": {op: made}}
        if op == "deleteAttachmentGroups":
            s["attachmentGroups"] = [g for g in s["attachmentGroups"] if g["id"] not in v["attachmentGroupIds"]]
            return {"platform": {op: {"isSuccess": True}}}
        if op == "editStudentAssignmentSubmission":
            s.update(status=v["status"], statusV2="TURNED_IN_ON_TIME", submittedAt="2026-12-24T18:00:00.000Z")
            return {"platform": {op: {"id": s["id"]}}}
        raise AssertionError(op)
