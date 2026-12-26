"""A change to himself, offered as a pull request: only when asked, in a copy, tested, shown whole, and sent on a yes. GitHub and the model are stand-ins."""
import base64
import hashlib
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import pytest
from test_github import Hub, account, signed_in, until
from test_reports import REPO, card, make

from jarvis import changes as mod
from jarvis.brain import Brain
from jarvis.changes import Changes, Trouble, as_diff, changed, kept_from_him, run_tests, unpack
from jarvis.config import load_config
from jarvis.github import API, GitHubError

BASE, TREE = "b" * 40, "t" * 40
WAS = {
    "jarvis/timer.py": b"def say(n):\n    return f'{n} minutes'\n", "jarvis/other.py": b"x = 1\n", "jarvis/supervisor.py": b"pass\n",
    "tests/test_timer.py": b"from jarvis.timer import say\n\n\ndef test_say():\n    assert say(2) == '2 minutes'\n", "tests/test_other.py": b"import jarvis.other\n\n\ndef test_it():\n    assert jarvis.other.x == 1\n",
    "tests/test_guide.py": b"def test_guide():\n    pass\n", "tests/test_together.py": b"def test_all():\n    pass\n", "start.bat": b"echo\r\n", "README.md": b"# Jarvis\n",
}
WISH = "Change yourself so that timers show the seconds"


def zipped(files=WAS) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("jarvis-abc/", "")
        for name, data in files.items():
            z.writestr(f"jarvis-abc/{name}", data)
    return out.getvalue()


class PublicPage(Hub):
    """The page with its code, the copy in their account, and pull requests."""

    def __init__(self):
        super().__init__()
        self.blobs, self.trees, self.commits, self.refs, self.pulls, self.forked, self.old_copy = {}, {}, {}, {}, [], False, False

    def __call__(self, url, data=None, token="", method=""):
        path = url.removeprefix(API)
        if path == f"/repos/{REPO}" and not token:
            return {"default_branch": "main"}
        if path == f"/repos/{REPO}/commits/main" and not token:
            return {"sha": BASE}
        if not re.match(rf"/repos/({REPO}/(pulls|forks|git)|sam-made-up/)", path) or self.down or self.gone:
            return super().__call__(url, data, token, method)
        self.asked.append((url, data, token))
        assert token
        if path.startswith(f"/repos/{REPO}/pulls"):
            if method == "GET":
                return [p for p in self.pulls if path.endswith(f"head={p['head']}")]
            assert data["head"].split(":")[1] in self.refs
            self.pulls.append({**data, "number": 60 + len(self.pulls)})
            return self.pulls[-1]
        if path == f"/repos/{REPO}/forks":
            self.forked = True
            return {"full_name": "sam-made-up/jarvis"}
        if path == f"/repos/{REPO}/git/commits/{BASE}":
            return {"tree": {"sha": TREE}}
        what = path.removeprefix("/repos/sam-made-up/jarvis")
        if what in ("/git/ref/heads/main", "/merge-upstream"):
            return {}
        if self.old_copy:
            raise GitHubError("refused", "no such tree", 404)
        kind, sha = what.removeprefix("/git/"), hashlib.sha1(json.dumps(data).encode()).hexdigest()
        if kind == "refs":
            name = data["ref"].removeprefix("refs/heads/")
            if name in self.refs:
                raise GitHubError("other", "exists", 422)
            self.refs[name] = data["sha"]
        elif method == "PATCH":
            self.refs[kind.removeprefix("refs/heads/")] = data["sha"]
        else:
            getattr(self, kind)[sha] = base64.b64decode(data["content"]) if kind == "blobs" else data
        return {"sha": sha}

    def offered(self, i=-1) -> dict:
        """{file: what is in it} of a pull request."""
        commit = self.commits[self.refs[self.pulls[i]["head"].split(":")[1]]]
        tree = self.trees[commit["tree"]]
        assert commit["parents"] == [BASE] and tree["base_tree"] == TREE
        return {r["path"]: self.blobs[r["sha"]] if r["sha"] else None for r in tree["tree"]}


class Model:
    """Writes the files it is told to: one dict of them for each go."""

    def __init__(self, *goes, title="Timers show seconds", summary="Timers say the seconds too. Nothing else is different."):
        self.goes, self.prompts, self.said = list(goes), [], {"title": title, "summary": summary}

    def __call__(self, prompt, folder, timeout, on_start):
        self.prompts.append(prompt)
        on_start(lambda: None)
        go = self.goes.pop(0) if self.goes else {}
        if isinstance(go, Exception):
            raise go
        for name, text in go.items():
            if text is None:
                (folder / name).unlink()
            else:
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(text.encode())
        (folder / mod.TOLD).write_text(json.dumps(self.said), encoding="utf-8")


GOOD = {"jarvis/timer.py": "def say(n):\n    return f'{n} minutes and 0 seconds'\n", "tests/test_timer.py": "from jarvis.timer import say\n\n\ndef test_say():\n    assert say(2) == '2 minutes and 0 seconds'\n"}


def changing(reports, folder: Path, model=None, test=None, **kw):
    """test(folder, tests): the names of those that fail."""
    hub = getattr(reports, "hub2", None) or PublicPage()
    c = Changes(reports, folder=folder, edit=model or Model(GOOD), version="1.2.0", fetch=hub, download=lambda repo, sha, to: to.write_bytes(zipped()), tools=lambda at: None,
                test=lambda at, tests, tools, on_start=None: (set(test(at, tests)) if test else set(), "what pytest said"), path=folder / "changes.json", user="sir", quiet_from="00:00", quiet_until="00:00", **kw)
    c.said = []
    c.announce = lambda text, card=None: c.said.append(text)
    return c


@pytest.fixture
def his(tmp_path):
    """his(model, test): a friend's copy, signed in to GitHub."""
    def make_one(model=None, test=None, names=(), signed=True):
        r = make(names=names)
        r.hub2 = PublicPage()
        r.github = (signed_in if signed else account)()[0]
        r.github._send = r.hub2
        r.changes = changing(r, tmp_path / "changes", model, test)
        return r
    return make_one


def made(r, wish=WISH):
    """Ask, say yes, and hear how it went."""
    assert "Shall I start?" in r.handle(wish)
    assert "I'm on it" in r.handle("yes")
    until(lambda: not r.changes.busy())
    r.changes.tell()
    return r.changes.said[-1]


# ---------- from asking to a pull request ----------
def test_from_asking_to_a_pull_request(his):
    r = his()
    said = made(r)
    assert "ready" in said and "public" in said and said.endswith("Shall I offer it there?")
    hub, shown = r.hub2, card(r)
    assert not any(token for _, _, token in hub.asked) and not hub.forked  # up to here he has only read
    assert "Timers say the seconds too" in shown and "sam-made-up" in shown
    for line in ("+    return f'{n} minutes and 0 seconds'", "-    return f'{n} minutes'", "+++ tests/test_timer.py"):
        assert line in shown
    assert "sending" in r.handle("Yes, please.")
    until(lambda: not r.changes.busy())
    assert "number 60" in r.changes.said[-1]
    [pull] = hub.pulls
    assert pull["title"] in shown and pull["body"] in shown  # exactly what was on the display
    assert pull["base"] == "main" and pull["head"].startswith("sam-made-up:jarvis-")
    assert hub.offered() == {k: v.encode() for k, v in GOOD.items()}
    [commit] = hub.commits.values()
    assert commit["author"]["email"] == "77+sam-made-up@users.noreply.github.com"  # never their real one
    assert r.sent[-1]["n"] == 60 and r.sent[-1]["kind"] == "change"
    assert not (r.changes.folder / r.changes.jobs[-1]["ref"]).exists()


@pytest.mark.parametrize("said", [
    "Change yourself so that timers show the seconds", "Jarvis, can you change yourself so timers show the seconds?", "add a chess clock to yourself", "build support for Deezer into yourself", "Fix the timer sound in your code",
    "Make a pull request that adds Deezer", "open a pull request on GitHub for a chess clock", "rewrite your code so that you speak slower at night"])
def test_ways_of_asking(his, said):
    assert "Shall I start?" in his().handle(said)


@pytest.mark.parametrize("said", [
    "change yourself to gold", "update yourself", "fix my essay", "add milk to my list", "mute yourself", "change the volume", "make yourself bigger", "how's my report?", "add Sara to the meeting", "fix this sentence", "introduce yourself",
    "what can you do?", "how do I make a pull request?"])
def test_what_is_no_request_to_change_himself(his, said):
    assert his().changes.handle(said) is None


def test_nothing_starts_without_a_yes(his):
    r = his()
    r.handle(WISH)
    assert "stay as I am" in r.handle("no") and not r.changes.jobs and not r.hub2.asked
    r.handle(WISH)
    assert r.handle("what's the time?") is None and r.handle("yes") is None and not r.changes.jobs


def test_a_no_sends_nothing_and_it_can_be_offered_later(his):
    r = his()
    made(r)
    assert "keep it" in r.handle("no") and not r.hub2.forked
    assert "Shall I offer it there?" in r.handle("offer my change")
    r.handle("yes")
    until(lambda: r.hub2.pulls)


def test_only_as_an_idea(his):
    r = his()
    made(r)
    assert "on your display" in r.handle("just report it instead") and "Suggestion: Timers say the seconds too" in card(r)
    r.handle("yes")
    assert r.hub2.posted and not r.hub2.forked


def test_asked_with_nothing_said(his):
    r = his()
    assert r.handle("make a pull request") == "What should I change, sir?" and r.asking()
    assert "Shall I start?" in r.handle("the timer should show seconds")


def test_fix_that_in_yourself(his):
    from test_reports import CRASH, ex

    r = his()
    r._recent.clear()
    assert "What should I change" in r.handle("fix that in yourself")
    r.after(ex("Search my email for Sara", steps=[CRASH]))
    assert "Shall I start?" in r.handle("fix that in yourself")
    wish = r.changes._wish[0]
    assert "email-search/AttributeError" in wish and "Sara" not in wish


# ---------- signing in ----------
def test_a_yes_before_signing_in_signs_in_first(his):
    r = his(signed=False)
    assert "sign in to GitHub before" in r.handle(WISH)
    r.handle("yes")
    until(lambda: not r.changes.busy())
    r.changes.tell()
    assert "code on your display" in r.handle("yes")
    until(lambda: r.hub2.pulls)


def test_where_nobody_can_sign_in_it_becomes_an_idea(his):
    r = his(signed=False)
    r.github = account(client="")[0]
    assert "pass it on as an idea" in r.handle(WISH) and "Suggestion:" in card(r)
    r.handle("yes")
    assert r.opened and not r.changes.jobs


# ---------- what is never offered ----------
@pytest.mark.parametrize("files, why", [
    ({"jarvis/supervisor.py": "x = 1\n"}, "updated"), ({".github/workflows/x.yml": "on: push\n"}, "updated"), ({"jarvis/new.exe": "x"}, "updated"), ({}, "couldn't find a way"),
    ({"jarvis/other.py": "x = 1\n" * 2000}, "too big")])
def test_what_he_does_not_offer(his, files, why):
    r = his(Model(files))
    said = made(r)
    assert why in said and "Nothing has been sent" in said
    assert "Suggestion:" in (r.handle("yes") and card(r))  # but the idea may go
    assert not r.hub2.forked and not (r.changes.folder / r.changes.jobs[-1]["ref"]).exists()


@pytest.mark.parametrize("name, kept", [
    ("jarvis/updates.py", True), ("jarvis/github.py", True), ("jarvis/changes.py", True), ("jarvis/in_public.py", True), ("CLAUDE.md", True), ("requirements.txt", True), ("installer/build.py", True), ("run_jarvis.bat", True),
    ("tests/conftest.py", True), ("jarvis/welcome/flow.py", True), ("jarvis/hud/x.dll", True),
    ("jarvis/phone.py", True), ("jarvis/pipeline_files.py", True), ("jarvis/github/__init__.py", True), ("jarvis/start.py", True), ("jarvis/start_up.py", False), ("jarvis/supervisor/__init__.py", True), ("jarvis/phone_alerts.py", False), ("jarvis/phone_button.py", True), ("jarvis/phone_car.py", True), ("jarvis/other_computer.py", True), ("jarvis/hud/__init__.py", True), ("jarvis/hud/static/gadgets.js", True), ("jarvis/brain.py", False), ("tests/test_brain.py", False), ("README.md", False), ("config.yaml", False), ("jarvis/hud/static/hud.js", False)])
def test_what_is_not_his_to_change(name, kept):
    assert kept_from_him(name) is kept


def test_what_breaks_something_gets_one_more_go(his):
    bad = {**GOOD, "jarvis/other.py": "x = 2\n"}
    model = Model(bad, {"jarvis/other.py": "x = 1\n"})
    r = his(model, lambda at, tests: ["tests/test_other.py::test_it"] if (at / "jarvis/other.py").read_text() == "x = 2\n" else [])
    assert "ready" in made(r)
    assert "tests/test_other.py::test_it" in model.prompts[1] and set(r.changes.jobs[-1]["files"]) == set(GOOD)


def test_what_still_breaks_something_is_not_offered(his):
    r = his(Model(GOOD, {}), lambda at, tests: ["tests/test_timer.py::test_say"] if "seconds" in (at / "jarvis/timer.py").read_text() else [])
    assert "broke something" in made(r) and not r.hub2.forked


def test_a_test_that_fails_here_anyway_is_not_held_against_it(his):
    r = his(test=lambda at, tests: ["tests/test_guide.py::test_guide"])
    assert "ready" in made(r) and "1 of the tests fail on this computer without the change too" in card(r)


def test_what_looks_private_goes_back_once_and_is_then_pointed_out(his):
    private = {**GOOD, "jarvis/timer.py": "# as Layla likes it\n" + GOOD["jarvis/timer.py"]}
    model = Model(private, GOOD)
    r = his(model, names=["Layla"])
    said = made(r)
    assert "Layla" in model.prompts[1] and "Layla" not in card(r) and "look at it first" not in said
    r = his(Model(private, private), names=["Layla"])
    said = made(r)
    assert "Do look at it first: it has Layla in it" in said and card(r).startswith("**Look at this first.**")


# ---------- when something goes wrong ----------
def test_a_plan_that_is_used_up(his):
    from jarvis.codex_backend import CodexError

    r = his(Model(CodexError("limit", "limit")))
    assert "limit was reached" in made(r)


def test_no_internet(his):
    r = his()
    r.changes.download = lambda *a: (_ for _ in ()).throw(GitHubError("offline"))
    assert "couldn't reach GitHub" in made(r)


def test_an_old_copy_on_github(his):
    r = his()
    made(r)
    r.hub2.old_copy = True
    r.handle("yes")
    until(lambda: not r.changes.busy())
    r.changes.tell()
    assert "Sync fork" in r.changes.said[-1] and "github.com/sam-made-up/jarvis" in card(r) and not r.hub2.pulls
    r.hub2.old_copy = False
    r.handle("yes")
    until(lambda: r.hub2.pulls)


def test_it_is_never_offered_twice(his):
    r = his()
    made(r)
    r.handle("yes")
    until(lambda: r.changes.jobs[-1]["state"] == "done")
    r.changes.jobs[-1]["files"] = {}
    r.changes._send_it(r.changes.jobs[-1])  # as after a crash just before it was noted
    assert len(r.hub2.pulls) == 1


def test_files_changed_after_they_were_shown_are_not_sent(his):
    r = his()
    made(r)
    (r.changes.folder / r.changes.jobs[-1]["ref"] / "offer/jarvis/timer.py").write_text("other")
    r.handle("yes")
    until(lambda: not r.changes.busy())
    assert not r.hub2.forked and r.changes.jobs[-1]["state"] == "asking"


def test_after_a_restart(his):
    r = his()
    c = r.changes
    c.jobs = [{"state": "running", "asked": "2026-12-24T01:00:00", "step": step, "ref": step, "request": "x y z", "told": True, "tries": 1, "title": "T", "summary": "S.", "files": {}, "checked": "", "by": "Claude"} for step in ("make", "offer")]
    c.resume()
    assert [j["state"] for j in c.jobs] == ["failed", "asking"]
    c.tell()
    assert "closed before it was done" in c.said[-1]


def test_stopping_it(his):
    r = his(Model(GOOD))
    real, r.changes.edit = r.changes.edit, lambda *a: (time.sleep(0.2), real(*a))
    r.handle(WISH), r.handle("yes")
    assert "Dropped" in r.handle("stop the change")
    until(lambda: not r.changes.busy())
    assert not r.changes.jobs


def test_one_question_at_a_time(his):
    r = his()
    r.handle(WISH), r.handle("yes")
    until(lambda: not r.changes.busy())
    r.handle("report a problem")
    r.changes.tell()
    assert not r.changes.said


def test_what_became_of_it(his):
    r = his()
    r.sent = [{"ref": "a", "title": "Change: x", "kind": "change", "code": "", "at": time.time(), "mine": True, "n": 1, "seen": 0, "state": "open", "next": 0}]
    r.hub.add("x", pull_request={"merged_at": "2026-12-25T00:00:00Z"})
    r.hub.issues[0]["state"] = "closed"
    assert "was accepted" in r.look()[0]
    r.sent[0].update(state="open", next=0)
    r.hub.issues[0]["pull_request"]["merged_at"] = None
    assert "put in by hand" in r.look()[0]


# ---------- the copy, for real ----------
def test_unpacking_stays_in_the_folder(tmp_path):
    bad = {**WAS, "../out.py": b"x", "a/../../b.py": b"x", "c:evil.py": b"x"}
    (tmp_path / "z.zip").write_bytes(zipped(bad))
    assert set(unpack(tmp_path / "z.zip", tmp_path / "in" / "jarvis")) == set(WAS)
    assert {p.name for p in tmp_path.iterdir()} == {"z.zip", "in"}


def test_what_counts_as_changed(tmp_path):
    (tmp_path / "z.zip").write_bytes(zipped())
    before = unpack(tmp_path / "z.zip", tmp_path / "j")
    (tmp_path / "j/jarvis/other.py").write_bytes(b"x = 1\r\n")  # only its line endings
    (tmp_path / "j/jarvis/timer.py").write_bytes(b"y = 2\r\n")
    (tmp_path / "j/README.md").unlink()
    (tmp_path / "j/jarvis/__pycache__").mkdir()
    (tmp_path / "j/jarvis/__pycache__/x.pyc").write_bytes(b"x")
    files = changed(tmp_path / "j", before, lambda n: WAS.get(n, b""))
    assert files == {"jarvis/timer.py": b"y = 2\n", "README.md": None}
    assert "+++ (deleted)" in as_diff(files, lambda n: WAS.get(n, b""))


def test_the_tests_are_really_run_with_nothing_of_the_users(tmp_path, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "a key of theirs")
    (tmp_path / "z.zip").write_bytes(zipped())
    copy = tmp_path / "w" / "jarvis"
    unpack(tmp_path / "z.zip", copy)
    (copy / "jarvis/timer.py").write_text("def say(n):\n    return 'no'\n")
    (copy / "tests/test_guide.py").write_text("import os\nfrom pathlib import Path\n\n\ndef test_guide():\n    assert 'GH_TOKEN' not in os.environ and Path.home().name == 'home'\n")
    tests = mod.tests_for(copy, ["jarvis/timer.py"])
    assert set(tests) == {"tests/test_timer.py", "tests/test_guide.py", "tests/test_together.py"}
    failed, said = run_tests(copy, tests, Path(pytest.__file__).parent.parent)
    assert failed == {"tests/test_timer.py::test_say"} and "minutes" in said


def test_tests_that_take_too_long_are_stopped(tmp_path):
    (tmp_path / "w/tests").mkdir(parents=True)
    (tmp_path / "w/tests/test_slow.py").write_text("import time\n\n\ndef test_it():\n    time.sleep(60)\n")
    with pytest.raises(Trouble) as e:
        run_tests(tmp_path / "w", ["tests/test_slow.py"], Path(pytest.__file__).parent.parent, minutes=0.02)
    assert e.value.kind == "timeout"


def test_what_runs_the_tests_is_pinned():
    lines = [x for x in (Path(mod.__file__).with_name("changes_tests.txt")).read_text().splitlines() if x and x[0] != "#"]
    assert any(x.startswith("pytest==") for x in lines) and all(re.fullmatch(r"\S+==\S+ --hash=sha256:[0-9a-f]{64}", x) for x in lines)


# ---------- in the whole of him ----------
def test_a_copy_with_its_own_project_has_none_of_this():
    from test_projects import FakeClaude

    cfg = load_config()
    cfg.raw["projects"] = {**(cfg.raw.get("projects") or {}), "links": {"Jarvis": "https://claude.ai/code/session_x"}}
    brain = Brain(cfg, ask=lambda *a, **k: "", claude=FakeClaude())
    assert brain.changes is None and brain.reports is None


def test_claude_changes_files_and_runs_nothing(tmp_path):
    from jarvis.claude_backend import ClaudeCode

    args = ClaudeCode(workdir=tmp_path)._args("claude-opus", "medium", "workspace-write", None)
    assert args[args.index("--tools") + 1] == "Read,Write,Edit,Glob,Grep"
    assert "Bash" not in " ".join(args) and sys.version_info
