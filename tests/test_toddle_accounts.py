"""Toddle at any school: other programmes than the IB Diploma, accounts that aren't a student's, and a sign-in that chose no programme.
The real toddle.js in a real Chrome, against a stand-in."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from jarvis import toddle as td
from jarvis.own_chrome import OwnChrome, _chrome
from jarvis.toddle import NotSignedIn, Toddle, ToddleError, is_mine
from jarvis.welcome import places

SITE = Path(__file__).with_name("toddle_site.html")
CHROME = _chrome() or next((p for p in ["/opt/pw-browsers/chromium"] if Path(p).is_file()), None)
STUDENT = {"token": "pretend", "id": "u", "org_id": "o", "user_type": "student", "projectGroups": [{"id": "g"}],
           "userCurriculumPrograms": [{"id": "p", "type": "IB_MYP", "label": "MYP"}]}
THIS_YEAR = [{"id": "c1", "title": "MYP4 Science", "academicYears": [{"id": "y0", "isCurrentAcademicYear": False}, {"id": "y", "isCurrentAcademicYear": True}]}]

needs_chrome = pytest.mark.skipif(not CHROME, reason="needs Chrome")


class School:
    def __init__(self):
        self.user, self.program, self.courses, self.asked = dict(STUDENT), {"id": "p", "type": "IB_MYP", "label": "MYP"}, THIS_YEAR, []

    def page(self) -> bytes:
        html = SITE.read_text(encoding="utf-8")
        start, end = html.index("localStorage.setItem('userInfo'"), html.index("const names")
        own = f"localStorage.setItem('userInfo', {json.dumps(json.dumps(self.user))}); localStorage.setItem('currentCurriculumProgram', {json.dumps(json.dumps(self.program))});\n"
        return (html[:start] + own + html[end:]).encode()

    def of(self, name: str) -> dict:
        return next(v for n, v in self.asked if n == name)


@pytest.fixture
def school(tmp_path, monkeypatch):
    s = School()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("content-type", "text/html" if self.path == "/" else "text/plain"); self.end_headers()
            self.wfile.write(s.page() if self.path == "/" else b"User-agent: *")

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            s.asked.append((body["operationName"], body["variables"]))
            answers = {"getUserCourses": {"courses": s.courses}, "getStudentTasks": {"tasks": {"edges": []}}, "getCalendarEventTags": {"calendarEventTags": []},
                       "getCalendarEventsDataQuery": {"calendarEvents": []}, "getTeacherTimetablePeriods": {"enrolledPeriodsV2": []}}
            self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers()
            self.wfile.write(json.dumps({"data": {"node": answers[body["operationName"]]}}).encode())

        def log_message(self, *a): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    s.url = f"http://127.0.0.1:{server.server_port}"
    s.toddle = Toddle(tmp_path, OwnChrome(tmp_path / "b", chrome=CHROME, flags=["--no-sandbox"]), site=s.url)
    monkeypatch.setattr(td, "SIGN_IN_SECONDS", 2)
    yield s
    s.toddle.chrome.let_go()
    server.shutdown()


@needs_chrome
@pytest.mark.parametrize("kind, groups", [("IB_MYP", []), ("UBD", []), ("IB_DP", ["g"])])
def test_the_calendar_is_asked_for_in_their_own_programme(school, kind, groups):
    school.program["type"] = kind
    assert school.toddle.data()["failed"] == []
    asked = school.of("getCalendarEventsDataQuery")["filters"]
    assert (asked["curriculumType"], asked["projectGroupIds"], asked["academicYearId"]) == (kind, groups, "y")
    assert school.of("getStudentTasks")["filters"]["projectGroupIds"] == groups


@needs_chrome
def test_a_sign_in_that_has_no_programme_open_uses_their_own(school):
    school.program = None
    assert school.toddle.data()["courses"] == ["MYP4 Science"]
    asked = school.of("getCalendarEventsDataQuery")["filters"]
    assert (asked["curriculumProgramId"], asked["curriculumType"]) == ("p", "IB_MYP")


@needs_chrome
def test_one_with_no_programme_at_all_is_not_said_to_be_signed_out(school):
    school.program = None
    school.user["userCurriculumPrograms"] = []
    with pytest.raises(ToddleError, match="signed in to Toddle, but") as e:
        school.toddle.data()
    assert not isinstance(e.value, NotSignedIn)


@needs_chrome
@pytest.mark.parametrize("kind, word", [("parent", "parent's"), ("staff", "teacher's")])
def test_an_account_he_cannot_read_is_named(school, kind, word):
    school.user["user_type"] = kind
    began = time.monotonic()
    with pytest.raises(ToddleError, match=word) as e:
        school.toddle.data()
    assert not isinstance(e.value, NotSignedIn) and time.monotonic() - began < 10 and not school.asked


@needs_chrome
def test_between_two_school_years_the_last_one_is_read(school):
    school.courses = [{**THIS_YEAR[0], "academicYears": [{"id": "y0", "isCurrentAcademicYear": False}, {"id": "y1", "isCurrentAcademicYear": False}]}]
    assert school.toddle.data()["failed"] == [] and school.of("getCalendarEventsDataQuery")["filters"]["academicYearId"] == "y1"


@needs_chrome
def test_no_classes_is_said_as_it_is(school):
    school.courses = []
    with pytest.raises(ToddleError, match="no classes"):
        school.toddle.data()


@needs_chrome
def test_nobody_signed_in(school):
    school.user, school.program = {}, None
    with pytest.raises(NotSignedIn):
        school.toddle.data()


@needs_chrome
def test_the_setup_says_so_when_it_is_a_parents_account(school, tmp_path):
    school.user["user_type"] = "parent"
    chrome = OwnChrome(tmp_path / "s", chrome=CHROME, flags=["--no-sandbox", "--headless=new"])
    a = places.Toddle(chrome, sleep=lambda s: time.sleep(min(s, 0.1)))
    a.url, a.shows, a.wrong = (x.replace(td.SITE, school.url) for x in (a.url, a.shows, a.wrong))
    a.connect()
    end = time.monotonic() + 20
    while not a.note and time.monotonic() < end:
        time.sleep(0.05)
    assert a.state == "waiting" and "parent's" in a.note
    a.close()


def test_a_grade_in_the_calendar_is_a_year_of_the_middle_years_too():
    courses = ["MYP4 Science (A.B)- 2027", "MYP4 Physics"]
    assert is_mine("Grade 9 Physics test", courses) and is_mine("Grade 10 Physics test", courses) is False and is_mine("Grade 11 Physics", ["DP1 - Physics HL"])
