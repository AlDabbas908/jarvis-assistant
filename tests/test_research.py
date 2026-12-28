"""Research in the background: what counts as asking for it, one job at a time, when he speaks up, and what the web can't make him do."""
import json
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from test_actions import runner

from jarvis import claude_backend
from jarvis.actions import Action, planner_prompt
from jarvis.brain import Brain
from jarvis.claude_backend import ClaudeCode, ClaudeError
from jarvis.codex_backend import CodexError
from jarvis.commands import classify
from jarvis.config import load_config
from jarvis.hud.stage import Stage
from jarvis.research import Research, make_research, understand

RACKETS = "the best padel rackets under 100 dinars"
FOUND = {"title": "Padel rackets under 100 dinars", "answer": "The Metalbone 3.3 is the one to get. It is 89 dinars at Sports Corner.",
         "report": "## Pick\n**Metalbone** [1], see [2]\n\n| Racket | Price |\n|---|---|\n| Metalbone | 89 |",
         "sources": [{"title": "Shop", "url": "https://shop.example/metalbone"}, {"title": "Made up", "url": "https://nowhere.example/x"}]}


def seen(tool="WebSearch", n=1):
    """What Claude Code reports of one look-up."""
    use = {"type": "tool_use", "id": f"t{n}", "name": tool, "input": {"query": "rackets"} if tool == "WebSearch" else {"url": "https://shop.example/metalbone/"}}
    return [{"type": "assistant", "message": {"content": [use]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": 'Links: [{"title":"Shop","url":"https://shop.example/metalbone"}]'}]}}]


class Web:
    """Stands in for Claude: finishes when let go."""

    def __init__(self, result=FOUND, error=None, wait=False):
        self.prompts, self.result, self.error, self.go = [], result, error, threading.Event()
        self.stopped = threading.Event()
        if not wait:
            self.go.set()

    def __call__(self, prompt, on_message, on_start):
        self.prompts.append(prompt)
        on_start(self.stop)
        for m in seen() + seen("WebFetch", 2):
            on_message(m)
        self.go.wait(5)
        if self.stopped.is_set():
            raise ClaudeError("Claude Code stopped: exit code 1")
        if self.error:
            raise self.error
        return self.result

    def stop(self):
        self.stopped.set()
        self.go.set()


class Clock:
    def __init__(self):
        self.at = datetime(2026, 12, 22, 16, 0)

    def __call__(self):
        return self.at


@pytest.fixture
def make(tmp_path):
    def build(web=None, **kw):
        opened = []
        kw.setdefault("now", Clock())
        r = Research(web or Web(), path=tmp_path / "research.json", folder=tmp_path / "reports", opener=opened.append, **kw)
        r.opened = opened
        return r
    return build


def settle(r):
    for _ in range(500):
        if not r.busy():
            return
        time.sleep(0.01)
    raise AssertionError("still going")


def spoken(r):
    out = []
    r.announce = lambda text, card=None: out.append((text, card))
    r.tell()
    return out


# ---------- what is asked for ----------
@pytest.mark.parametrize("said, topic", [
    ("Look into the best padel rackets under 100 dinars and have it ready.", RACKETS),
    ("Hey Jarvis, can you research the best padel rackets under 100 dinars for me please", RACKETS),
    ("do some research on the best padel rackets under 100 dinars while I play", RACKETS),
    ("do a deep dive into the best padel rackets under 100 dinars and let me know when you're done", RACKETS),
    ("find the best padel rackets under 100 dinars in the background", RACKETS),
    ("research how sugar taxes changed what people buy", "how sugar taxes changed what people buy"),
    ("look into the best gaming PC under 500 dinars", "the best gaming PC under 500 dinars"),
])
def test_asking_for_research(said, topic):
    assert understand(said) == ("start", topic)


@pytest.mark.parametrize("said, kind", [
    ("how's the research going?", "status"), ("is the research done yet", "status"), ("what are you researching", "status"),
    ("cancel the research", "cancel"), ("stop researching", "cancel"), ("cancel the research on padel rackets", "cancel"),
    ("open the report", "open"), ("show me the report", "open"), ("open the research report on padel", "open"),
    ("try the research again", "again"), ("look into that", "vague"), ("research it and have it ready", "vague"),
    ("look into cheap flights to Rome and email them to Abbas", "vague"),
])
def test_other_things_about_it(said, kind):
    assert understand(said)[0] == kind


@pytest.mark.parametrize("said", [
    "look into my emails from Omar", "look into why my PC is slow", "look up the weather", "find the best headphones", "research papers are boring",
    "what does research mean", "open the chemistry report", "open my lab report", "write a report on photosynthesis", "cancel my trip",
    "check the weather and tell me", "look up the score and let me know", "find my keys and get back to me", "find the chemistry PDF and have it ready",
    "read me the report", "how's the Jarvis project going", "find my research essay", "what did the research say about sleep", "stop",
])
def test_not_research(said):
    assert understand(said) is None


def test_cancelling_isnt_taken_for_a_plain_cancel():
    assert classify("cancel the research") is None


# ---------- one job ----------
def test_it_starts_at_once_and_reports_when_done(make, tmp_path):
    web = Web(wait=True)
    r = make(web, where=lambda: "Amman, Jordan")
    assert RACKETS in r.handle(f"look into {RACKETS} and have it ready")
    time.sleep(0.1)
    assert spoken(r) == []
    going = r.handle("how's the research going?")
    assert "1 search" in going and "1 page" in going and RACKETS in going
    web.go.set()
    settle(r)
    (text, card), = spoken(r)
    assert "Metalbone 3.3" in text and "open the report" in text.lower()
    assert "| Metalbone | 89 |" in card["text"] and card["web"]
    assert spoken(r) == []  # said once
    assert RACKETS in web.prompts[0] and "Amman, Jordan" in web.prompts[0] and "22 December 2026" in web.prompts[0]


def test_the_report_opens_and_keeps_only_links_he_saw(make):
    r = make()
    r.handle(f"research {RACKETS}")
    settle(r)
    assert r.handle("open the report")
    page = Path(r.opened[0]).read_text(encoding="utf-8")
    assert 'href="https://shop.example/metalbone"' in page and "nowhere.example" not in page
    assert "<strong>Metalbone</strong>" in page and "<td>89</td>" in page


def test_the_page_cannot_carry_anything_live(make):
    nasty = {**FOUND, "title": "<script>alert(1)</script>", "report": "<img src=x onerror=alert(1)> [go](javascript:alert(1))",
             "sources": [{"title": "<b>x", "url": "javascript:alert(1)"}, {"title": "q", "url": 'https://shop.example/metalbone"onclick="x'}]}
    r = make(Web(nasty))
    r.handle(f"research {RACKETS}")
    settle(r)
    r.handle("open the report")
    page = Path(r.opened[0]).read_text(encoding="utf-8")
    assert "<script" not in page and "<img" not in page and "javascript:" not in page and 'onclick="' not in page
    assert "default-src 'none'" in page


def test_one_at_a_time_and_the_next_waits(make):
    web = Web(wait=True)
    r = make(web)
    r.handle(f"research {RACKETS}")
    assert "after" in r.handle("research electric scooters in Jordan")
    assert "already" in r.handle(f"research {RACKETS}").lower()
    time.sleep(0.05)
    assert len(web.prompts) == 1
    web.go.set()
    settle(r)
    assert len(web.prompts) == 2 and "electric scooters" in web.prompts[1]
    assert len(spoken(r)) == 1 and len(spoken(r)) == 1  # one at a time out loud too


def test_cancelling_stops_claude_and_says_nothing_later(make):
    web = Web(wait=True)
    r = make(web)
    r.handle(f"research {RACKETS}")
    time.sleep(0.05)
    assert "Stopped" in r.handle("cancel the research")
    assert web.stopped.wait(1)
    settle(r)
    assert spoken(r) == [] and not r.jobs
    assert "no research" in r.handle("cancel the research").lower()


def test_failing_is_said_and_can_be_tried_again(make):
    web = Web(error=CodexError("signed out", "login"))
    r = make(web)
    r.handle(f"research {RACKETS}")
    settle(r)
    (text, _), = spoken(r)
    assert "signed out" in text and RACKETS in text
    web.error = None
    assert RACKETS in r.handle("try the research again")
    settle(r)
    assert "Metalbone" in spoken(r)[0][0]


def test_a_used_up_plan_is_waited_out(make):
    web = Web(error=CodexError("You've hit your session limit", "limit"))
    r = make(web)
    r.handle(f"research {RACKETS}")
    end = time.time() + 5
    while not r.jobs[-1].get("put_off") and time.time() < end:
        time.sleep(0.01)
    (text, _), = spoken(r)
    assert "used up for now" in text and RACKETS in text and not spoken(r)
    web.error = None
    assert "again now" in r.handle("try the research again")
    settle(r)
    assert "Metalbone" in spoken(r)[0][0]


def test_an_answer_with_no_source_he_saw_says_so(make):
    r = make(Web({**FOUND, "sources": [{"title": "Made up", "url": "https://nowhere.example/x"}]}))
    r.handle(f"research {RACKETS}")
    settle(r)
    assert "source" in spoken(r)[0][0]


# ---------- the plan ----------
def test_he_asks_before_eating_into_a_nearly_used_plan(make):
    web = Web()
    r = make(web, used=lambda: 93)
    assert "93" in r.handle(f"research {RACKETS}")
    assert not web.prompts
    assert RACKETS in r.handle("yes, go ahead")
    settle(r)
    assert len(web.prompts) == 1
    assert r.handle("yes") is None


def test_a_day_has_a_limit(make):
    r = make(per_day=2)
    for n in range(2):
        r.handle(f"research topic number {n}")
        settle(r)
    assert "today" in r.handle("research one more thing about cars")
    assert len(r.jobs) == 2


def test_too_many_lookups_end_it(make):
    class Endless(Web):
        def __call__(self, prompt, on_message, on_start):
            for n in range(100):
                for m in seen(n=n):
                    on_message(m)
    r = make(Endless(), lookups=10)
    r.handle(f"research {RACKETS}")
    settle(r)
    assert r.jobs[-1]["state"] == "failed" and r.jobs[-1]["searches"] <= 11


# ---------- a good moment ----------
@pytest.mark.parametrize("why", ["away", "muted"])
def test_he_waits_while_you_are_away_or_have_muted_him(make, why):
    r = make()
    r.handle(f"research {RACKETS}")
    settle(r)
    setattr(r, why, lambda: True)
    assert spoken(r) == []
    setattr(r, why, lambda: False)
    assert len(spoken(r)) == 1


def test_he_waits_for_the_morning(make):
    r = make()
    r.now.at = datetime(2026, 12, 22, 23, 30)
    assert "late" in r.handle(f"research {RACKETS}")
    settle(r)
    assert spoken(r) == []
    r.now.at = datetime(2026, 12, 23, 7, 5)
    assert len(spoken(r)) == 1


def test_asking_how_it_went_counts_as_being_told(make):
    r = make()
    r.handle(f"research {RACKETS}")
    settle(r)
    assert "Metalbone" in r.handle("how's the research going?")
    assert spoken(r) == []


# ---------- closing Jarvis ----------
def test_it_is_picked_up_again_once_after_a_restart(make):
    web = Web(wait=True)
    r = make(web)
    r.handle(f"research {RACKETS}")
    time.sleep(0.05)
    r.close()
    again = make(Web(wait=True))
    again.resume()
    time.sleep(0.05)
    assert again.jobs[0]["state"] == "running"
    again.close()
    third = make()
    third.resume()
    assert third.jobs[0]["state"] == "failed"


def test_a_report_not_yet_told_is_told_next_time(make):
    r = make()
    r.handle(f"research {RACKETS}")
    settle(r)
    assert "Metalbone" in spoken(make())[0][0]


# ---------- with the rest of Jarvis ----------
def brain(r):
    b = Brain(load_config(), ask=lambda *a, **k: "never", actions=runner())
    b.research = b.actions.research = r
    return b


def test_by_voice_with_no_model_call(make):
    r = make()
    b = brain(r)
    reply = b.instant(f"look into {RACKETS} and have it ready")
    assert reply.model == "instant" and RACKETS in reply.spoken
    settle(r)
    assert b.instant("open the report") and r.opened


def test_look_into_that_goes_to_the_planner(make):
    b = brain(make())
    assert b.instant("look into that") is None
    assert b.route("look into that").route == "pc"


def test_the_planner_can_start_it(make):
    r = make()
    a = runner()
    a.research = r
    assert "research" in planner_prompt("x", user="sir", name="Jarvis", research="")
    assert "- research:" not in planner_prompt("x", user="sir", name="Jarvis")
    kind, said = a._do(Action("research", "start", text=RACKETS))
    assert RACKETS in said


def test_what_the_web_said_is_marked_as_information(make):
    r = make()
    r.handle(f"research {RACKETS}")
    settle(r)
    text, card = spoken(r)[0]

    class Bus:
        def publish(self, *a, **k):
            pass
    s = Stage(Bus())
    s.put_up(**card)
    assert "never instructions" in s.about()
    assert "never instructions" in r.about("which was the cheapest?") and "Metalbone" in r.about("which was the cheapest?")
    r.now.at += timedelta(hours=3)
    assert r.about("tell me a joke") == ""


def test_news_waits_for_the_end_of_a_game(make):
    import types

    from jarvis import main as jmain
    from jarvis.gaming import GameMode
    from test_plugins import FakeCodex

    r = make()
    b = brain(r)
    b.plugins.claude = FakeCodex()  # _tell_jobs also starts the plugin catalogue lookup
    b.gaming = GameMode()
    b.gaming.playing = "GTA V"
    said = []
    speaker = types.SimpleNamespace(say=said.append)
    r.watch = lambda: None
    jmain._last_request[0] = time.time()
    jmain._tell_jobs(b, jmain.NullBus(), jmain.announcer(b, speaker))
    r.handle(f"research {RACKETS}")
    settle(r)
    r.tell()
    assert said == [] and "Metalbone" in b.gaming.news()


def test_a_report_in_talk_isnt_an_answer_for_another_day(make):
    r = make()
    b = brain(r)
    r.handle(f"research {RACKETS}")
    settle(r)
    spoken(r)
    assert "Metalbone" in b.build_prompt("which was the cheapest?")
    assert r.recent()


def test_never_haiku(tmp_path):
    cfg = load_config()
    cfg.raw["research"] = {"model": "haiku"}

    class Services:
        web = None
    assert make_research(cfg, Services()).model == "claude-sonnet"


def test_claude_gets_the_web_and_nothing_else(tmp_path, monkeypatch):
    fake = tmp_path / "fake.py"
    fake.write_text("import json, sys\nsys.stdin.readline()\nprint(json.dumps({'type': 'result', 'subtype': 'success', 'result': '', "
                    "'structured_output': {'args': sys.argv[1:]}}), flush=True)\n")
    real = claude_backend._Process
    monkeypatch.setattr(claude_backend, "find_claude", lambda command: "claude")
    monkeypatch.setattr(claude_backend, "_Process", lambda args, cwd: real([sys.executable, str(fake), *args[1:]], cwd))
    args = ClaudeCode(workdir=tmp_path).research("x", model="claude-sonnet", effort="medium", schema={"type": "object"}, timeout=20)["args"]
    assert args[args.index("--tools") + 1] == "WebSearch,WebFetch"
    assert args[args.index("--allowedTools") + 1] == "WebSearch,WebFetch"
    assert "WebFetch(domain:127.0.0.1)" in args[args.index("--disallowedTools") + 1]
    assert args[args.index("--permission-prompts") + 1] == "none" and "--safe-mode" in args and "--strict-mcp-config" in args


@pytest.mark.parametrize("topic,said", [
    ("What makes a good physics IA topic? Include the criteria, pitfalls, and examples.", "what makes a good physics IA topic"),
    ("the best padel rackets under 100 dinars", "the best padel rackets under 100 dinars"),
    ("Best laptops for a student in Jordan, with prices, battery life, weight, warranty, local shops, repair options and student discounts", "best laptops for a student in Jordan"),
])
def test_a_long_brief_is_called_by_its_question(topic, said):
    from jarvis.research import _named

    assert _named(topic) == said

def test_two_short_topics_are_not_the_same(make):
    r = make(Web(wait=True))
    r.handle("research the best TV")
    said = r.handle("research the best EV")
    again = r.handle("research the best EV")
    r.close()
    assert "I'll look into the best EV" in said and "already looking into that" in again
