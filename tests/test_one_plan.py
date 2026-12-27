"""With ChatGPT alone, or Claude alone: looking things up goes to the one that is there, and what only the other can do is said plainly."""
import json
from types import SimpleNamespace

import pytest

from jarvis import abilities, services
from jarvis.codex_backend import CodexError, Patience
from jarvis.codex_server import RESEARCH_RULES, AppServer, CodexServer, as_messages, strict
from jarvis.config import load_config
from jarvis.guide import FEATURES
from jarvis.page_look import Seen, Trouble
from jarvis.research import confirmed, follow
from jarvis.services import CHATGPT, CLAUDE, LUNA, SOL, Services
from jarvis.walk_sources import Sources

SCHEMA = {"type": "object"}


class One:
    """Either of the two, looking things up."""

    def __init__(self, *errors):
        self.errors, self.asked, self.meters = list(errors), [], {}

    def research(self, prompt, *, model, effort, schema, timeout, on_message=None, on_start=None):
        self.asked.append(model)
        if self.errors and (e := self.errors.pop(0)):
            raise e
        return {"found": model}


def made(codex=None, claude=None):
    cfg = load_config()
    cfg.codex["enabled"] = codex is not None
    return Services(cfg, lambda: codex, claude)


def look(s):
    return s.web.research("x", model="claude-sonnet", effort="low", schema=SCHEMA, timeout=90)


# ---------- which of the two ----------
def test_each_alone_does_it_and_by_its_own_name():
    codex, claude = One(), One()
    s = made(codex=codex)
    assert look(s) == {"found": SOL} and s.web.plan() == CHATGPT
    s = made(claude=claude)
    assert look(s) == {"found": "claude-sonnet"} and s.web.plan() == CLAUDE
    assert made(codex=lambda *a, **k: "").web is None  # a ChatGPT that can only be asked through codex exec


@pytest.mark.parametrize("kind", ["limit", "login", "missing", "down"])
def test_the_other_takes_over(kind):
    codex, claude = One(), One(CodexError("no", kind))
    s = made(codex, claude)
    assert look(s) == {"found": SOL} and s.web.plan() == CHATGPT and s.used(CLAUDE) == 0
    assert look(s) == {"found": SOL} and len(claude.asked) == 1  # and isn't asked in vain again


def test_what_would_fail_with_either_isnt_tried_twice():
    codex, claude = One(), One(CodexError("too much", "too_much"))
    with pytest.raises(CodexError):
        look(made(codex, claude))
    assert not codex.asked


def test_the_free_chatgpt_plan_has_a_lighter_model():
    codex = One(CodexError("no such model for you", "model"))
    s = made(codex=codex)
    assert look(s) == {"found": LUNA} and codex.asked == [SOL, LUNA]
    codex.errors = [CodexError("nor that", "model")]
    with pytest.raises(CodexError):
        look(s)
    assert codex.asked == [SOL, LUNA, LUNA]


def test_the_one_they_asked_for():
    codex, claude = One(), One()
    s = made(codex, claude)
    s.only = CHATGPT
    look(s)
    assert codex.asked and not claude.asked


def test_the_lighter_one_also_when_claude_is_there_but_can_do_nothing():
    codex, claude = One(CodexError("no such model for you", "model")), One(CodexError("used up", "limit"))
    s = made(codex, claude)
    assert look(s) == {"found": LUNA} and codex.asked == [SOL, LUNA] and len(claude.asked) == 1
    assert look(s) == {"found": LUNA} and codex.asked == [SOL, LUNA, LUNA]


def test_the_next_one_starts_its_count_anew_and_has_only_the_time_left(monkeypatch):
    now, given = [1000.0], []
    monkeypatch.setattr(services.time, "time", lambda: now[0])

    class Slow(One):
        def research(self, prompt, *, timeout, on_message=None, **kw):
            given.append(timeout)
            for n in range(4):
                on_message({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"{id(self)}{n}", "name": "WebSearch"}]}})
            now[0] += 60
            return super().research(prompt, timeout=timeout, **kw)
    s, (on_message, _) = made(Slow(), Slow(CodexError("used up", "limit"))), follow(5)
    s.web.research("x", model="m", effort="low", schema=SCHEMA, timeout=100, on_message=on_message)
    assert given == [100, 40]
    given.clear()
    s = made(Slow(), Slow(CodexError("used up", "limit")))
    with pytest.raises(CodexError) as e:
        s.web.research("x", model="m", effort="low", schema=SCHEMA, timeout=70, on_message=follow(5)[0])
    assert given == [70] and e.value.service == CLAUDE  # whose plan it was, to be told by name


# ---------- ChatGPT's own way ----------
def item(action, results, **more):
    return {"type": "webSearch", "id": "s1", "query": "q", "action": action, "results": results, **more}


def test_only_addresses_it_came_across_are_kept():
    on_message, links = follow(5)
    for i in (item({"type": "search", "query": "q"}, [{"title": "A", "url": "https://a.example.com/x"}]), item({"type": "openPage", "url": "https://b.example.com/y"}, [{"title": "B"}], id="s2"),
              item({"type": "openPage", "url": "https://made-up.example.com"}, [{"title": "Internal Error"}], id="s3"), item({"type": "openPage", "url": "https://nothing.example.com"}, None, id="s4"),
              {"type": "agentMessage", "text": "https://said.example.com"}):
        for m in as_messages(i):
            on_message(m)
    kept = confirmed([{"title": "t", "url": f"https://{u}"} for u in ("a.example.com/x", "b.example.com/y", "made-up.example.com", "nothing.example.com", "said.example.com")], links)
    assert [bool(s["url"]) for s in kept] == [True, True, False, False, False]


def test_it_has_the_web_and_nothing_else(tmp_path):
    asked = {}

    class Server:
        alive = True

        def ask(self, prompt, **kw):
            asked.update(kw)
            kw["on_item"](item({"type": "search"}, []))
            return json.dumps({"ok": 1})
    codex, told = CodexServer(workdir=tmp_path), []
    codex._get = Server
    assert codex.research("x", model=SOL, effort="low", schema=SCHEMA, timeout=9, on_message=told.append) == {"ok": 1}
    assert asked["only_web"] and asked["sandbox"] == "read-only" and asked["rules"] == RESEARCH_RULES and len(told) == 2
    codex._get = lambda: None  # never through codex exec, which has this computer's files
    with pytest.raises(CodexError):
        codex.research("x", model=SOL, effort="low", schema=SCHEMA, timeout=90)


def test_a_field_that_may_be_left_out():
    """ChatGPT turned the whole job down for one, so no prices were ever compared with it alone."""
    from jarvis.deals import SCHEMA as deals

    def check(s):
        if isinstance(s, dict):
            if s.get("type") == "object":
                assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
            for v in s.values():
                check(v)
    made = strict(deals)
    check(made)
    assert made["properties"]["usual_price"]["anyOf"][1] == {"type": "null"} and "usual_price" not in deals["required"] and strict(made) == made


def test_too_many_look_ups_end_it():
    import queue

    box, stopped = queue.Queue(), []
    s = AppServer.__new__(AppServer)
    s.alive, s._interrupt = True, lambda *a: stopped.append(a)
    box.put({"method": "item/completed", "params": {"threadId": "t", "item": item({"type": "search"}, [])}})

    def enough(_):
        raise CodexError("enough", "too_much")
    with pytest.raises(CodexError, match="enough"):
        s._collect(box, "t", "u", SOL, 5, None, Patience(CodexError, "ChatGPT", "low"), enough)
    assert stopped == [("t", "u")]


# ---------- a walkthrough, whose pages ChatGPT doesn't pass on ----------
def test_the_pages_it_cites_are_read_here(monkeypatch):
    page, shut = "https://a.example.com/pancakes", "https://b.example.com/pancakes"

    class Web:
        def research(self, prompt, on_message=None, **kw):
            for m in as_messages(item({"type": "search"}, [{"title": "A", "url": page}, {"title": "B", "url": shut}])):
                on_message(m)
            return {"sources": [{"title": "A", "url": page}, {"title": "B", "url": shut}, {"title": "C", "url": "https://made-up.example.com/x"}]}

    class Pages:
        asked = []

        def look(self, url):
            self.asked.append(url)
            if url == shut:
                raise Trouble("not_allowed")
            return Seen(url, lines=["Whisk the flour"])
    src, got = Sources(Web(), None, pages=Pages()), {}
    monkeypatch.setattr(src, "_finish", lambda plan, topic, links, read: got.update(read))
    src.prepare("making pancakes", False, None)
    assert got == {page: "Whisk the flour"} and Pages.asked == [page, shut]


# ---------- what one of them can't do ----------
def test_every_feature_of_one_plan_alone_has_something_in_its_place():
    keys = {f.key for f in FEATURES}
    assert set(abilities.INSTEAD) <= keys
    of_claude = {f.key for f in FEATURES if "services.claude" in f.needs or {"skills", "skill_maker", "projects", "room"} & set(f.needs)}
    assert of_claude | abilities._OF_CHATGPT == set(abilities.INSTEAD)


def test_it_is_said_with_what_does_work():
    f = next(f for f in FEATURES if f.key == "errands")
    guide = SimpleNamespace(brain=SimpleNamespace(cfg=load_config(), services=made(codex=One())), missing=lambda f: "errands", user="sir")
    assert "Claude, signed in" in abilities.lacks(guide, f) and "research something" in abilities.lacks(guide, f)
    guide.brain.services = made(One(), One())
    assert "Without it" not in abilities.lacks(guide, f)  # it's there, and only switched off
    orders = next(f for f in FEATURES if f.key == "orders")
    guide.missing, guide.brain.services = lambda f: "orders", made(claude=One())
    assert "ChatGPT, signed in" in abilities.lacks(guide, orders) and "Outlook" in abilities.lacks(guide, orders)
