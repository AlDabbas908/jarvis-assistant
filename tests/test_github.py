"""Signing in to GitHub and out again, and posting as the user. GitHub, the browser and the keychain are stand-ins."""
import json
import subprocess
import threading
import time
import types
import urllib.request

import pytest
from test_reports import CRASH, REPO, card, ex, filled, make

from jarvis import github as mod
from jarvis import removal
from jarvis.config import load_config
from jarvis.github import API, DEVICE, SITE, GitHub, GitHubError, Keychain
from jarvis.welcome import github as step

CLIENT, TOKEN = "Ov23liMadeUp00000000", "gho_" + "a1B2" * 9
NEXT = "ghr_" + "c3D4" * 19
REAL = {k: getattr(Keychain, k) for k in ("read", "write", "clear")}  # conftest.py puts them out of use


class Kept:
    def __init__(self, value="", works=True):
        self.value, self.works = value, works

    def read(self):
        return self.value

    def write(self, value):
        if not self.works:
            raise GitHubError("unsafe")
        self.value = value

    def clear(self):
        self.value = ""


class Hub:
    """GitHub's sign-in pages and API."""

    def __init__(self):
        self.answers, self.scope, self.asked, self.down, self.posted, self.gone = [], "public_repo", [], False, [], False

    def __call__(self, url, data=None, token="", method=""):
        self.asked.append((url, data, token))
        if self.down:
            raise GitHubError("offline")
        assert not token or url.startswith(f"{API}/")
        if url == f"{SITE}/login/device/code":
            assert data == {"client_id": CLIENT, "scope": "public_repo"}
            return {"device_code": "d" * 40, "user_code": "WDJB-MJHT", "verification_uri": DEVICE, "expires_in": 900, "interval": 5}
        if url == f"{SITE}/login/oauth/access_token":
            assert "client_secret" not in data and (data["device_code"] == "d" * 40 if "device" in data["grant_type"] else data["refresh_token"] == NEXT)
            return self.answers.pop(0) if self.answers else {"error": "bad_refresh_token"} if "refresh_token" in data else {"access_token": TOKEN, "scope": self.scope, "token_type": "bearer"}
        if url == f"{API}/credentials/revoke":
            assert not token and data["credentials"][0] == TOKEN
            return {}
        if token != TOKEN or self.gone:
            raise GitHubError("out", "", 401)
        if url == f"{API}/user":
            return {"login": "sam-made-up", "id": 77}
        if url == f"{API}/repos/{REPO}/issues":
            self.posted.append(data)
            return {"number": 40 + len(self.posted)}
        raise GitHubError("refused", "", 404)


def account(kept="", client=CLIENT, works=True):
    hub, opened, slept = Hub(), [], []
    g = GitHub(client, keychain=Kept(kept, works), send=hub, opener=opened.append, sleep=slept.append)
    g.opened, g.slept = opened, slept
    return g, hub


def signed_in():
    return account(f"sam-made-up:{TOKEN}")


def until(true, seconds=5):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it never came true"
        time.sleep(0.01)


# ---------- the sign-in ----------
def test_signing_in():
    g, hub = account()
    hub.answers = [{"error": "authorization_pending"}, {"error": "slow_down"}]
    code = g.begin()
    assert code.shown == "WDJB-MJHT" and g.login == ""
    assert g.wait(code) == "sam-made-up" == g.login
    assert g.keychain.value == f"sam-made-up:{TOKEN}"
    assert sum(g.slept) == 5 + 5 + 10  # as slowly as GitHub asks


@pytest.mark.parametrize("answer, kind", [({"error": "access_denied"}, "refused"), ({"error": "expired_token"}, "late"), ({"error": "device_flow_disabled"}, "off"), ({"error": "what?"}, "other")])
def test_a_sign_in_that_comes_to_nothing(answer, kind):
    g, hub = account()
    hub.answers = [answer]
    with pytest.raises(GitHubError) as e:
        g.wait(g.begin())
    assert e.value.kind == kind and not g.login and not g.keychain.value


@pytest.mark.parametrize("scope, works, kind", [("", True, "refused"), ("read:user", True, "refused"), ("public_repo", False, "unsafe")])
def test_a_sign_in_he_cannot_use_or_keep_is_cancelled(scope, works, kind):
    g, hub = account(works=works)
    hub.scope = scope
    with pytest.raises(GitHubError) as e:
        g.wait(g.begin())
    assert e.value.kind == kind and not g.login
    assert hub.asked[-1][0].endswith("/credentials/revoke")


def test_the_internet_may_come_and_go_meanwhile():
    g, hub = account()
    code = g.begin()
    hub.down = True
    g._sleep = lambda s: (g.slept.append(s), setattr(hub, "down", len(g.slept) < 25))
    assert g.wait(code) == "sam-made-up"


def test_a_new_code_ends_the_wait_for_the_old_one():
    g, _ = account()
    old = g.begin()
    g._sleep = lambda s: g.stop()
    with pytest.raises(GitHubError, match="stopped"):
        g.wait(old)
    assert not g.login


def test_without_a_registered_app_nobody_can_sign_in():
    g, hub = account(client="")
    assert not g.available
    with pytest.raises(GitHubError):
        g.begin()
    assert not hub.asked


def test_config_yaml_has_the_number_of_the_real_app():
    assert mod.make_github(load_config()).available


def test_signing_out_deletes_it_and_has_github_cancel_it():
    g, hub = signed_in()
    assert g.login == "sam-made-up" and g.sign_out() and not g.login and not g.keychain.value
    assert hub.asked[-1] == (f"{API}/credentials/revoke", {"credentials": [TOKEN]}, "")
    g, hub = signed_in()
    hub.down = True
    assert not g.sign_out() and not g.keychain.value  # gone from here all the same


def test_one_that_lasts_eight_hours_is_renewed(monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(mod.time, "time", lambda: now[0])
    g, hub = account()
    short = {"access_token": TOKEN, "scope": "public_repo", "expires_in": 28800, "refresh_token": NEXT, "refresh_token_expires_in": 15897600}
    hub.answers = [short]
    g.wait(g.begin())
    asked = len(hub.asked)
    g.call("GET", "/user")
    assert len(hub.asked) == asked + 1  # still good
    now[0] += 28800
    hub.answers = [short]
    g.call("GET", "/user")
    assert len(hub.asked) == asked + 3 and g.keychain.value == f"sam-made-up:{TOKEN}:{int(now[0]) + 28800}:{NEXT}"
    g.sign_out()
    assert hub.asked[-1][1] == {"credentials": [TOKEN, NEXT]}


def test_one_left_for_too_long_has_ended(monkeypatch):
    g, hub = account(f"sam-made-up:{TOKEN}:1000:{NEXT}")
    assert g.login
    hub.down = True
    with pytest.raises(GitHubError) as e:
        g.call("GET", "/user")
    assert e.value.kind == "offline" and g.login  # no reason to sign them out
    hub.down = False
    with pytest.raises(GitHubError) as e:
        g.call("GET", "/user")
    assert e.value.kind == "out" and not g.login


def test_ended_on_github():
    g, hub = signed_in()
    hub.gone = True
    with pytest.raises(GitHubError) as e:
        g.call("GET", "/user")
    assert e.value.kind == "out" and not g.login and not g.keychain.value


# ---------- where it goes ----------
def test_it_never_goes_anywhere_but_to_the_api(monkeypatch):
    for url in (f"{SITE}/login", "https://api.github.com.evil.example/x", "http://api.github.com/x"):
        with pytest.raises(GitHubError):
            mod.send(url, token=TOKEN)
    ask = urllib.request.Request(f"{API}/x", headers={"Authorization": "Bearer x"})
    assert mod._Stay().redirect_request(ask, None, 302, "", {}, "https://elsewhere.example/x") is None
    assert mod._Stay().redirect_request(ask, None, 302, "", {}, f"{API}/y").full_url == f"{API}/y"


@pytest.fixture
def real(monkeypatch):
    for k, v in REAL.items():
        monkeypatch.setattr(Keychain, k, v)


def test_the_keychain_of_a_mac(real):
    kept, ran = {}, []

    def run(args, input="", **kw):
        ran.append(args)
        if args[1:] == ["-i"]:
            kept["it"] = input.split('-w "')[1].split('"')[0]
        elif args[1] == "delete-generic-password":
            kept.clear()
        return subprocess.CompletedProcess(args, 0 if args[1] != "find-generic-password" or kept else 44, stdout=kept.get("it", "") + "\n")
    k = Keychain(run, "darwin")
    assert k.read() == ""
    k.write(f"sam:{TOKEN}")
    assert k.read() == f"sam:{TOKEN}" and not any(TOKEN in str(a) for a in ran)  # other programs can see a command
    k.clear()
    assert k.read() == ""


def test_the_credential_manager_of_windows(real, monkeypatch):
    kept = {}

    class NotFound(Exception):
        winerror = 1168

    def read(name, kind):
        if name not in kept:
            raise NotFound
        return {"CredentialBlob": kept[name].encode("utf-16-le")}
    monkeypatch.setitem(__import__("sys").modules, "win32cred", types.SimpleNamespace(CRED_TYPE_GENERIC=1, CRED_PERSIST_LOCAL_MACHINE=2, CredRead=read,
                        CredWrite=lambda c, flags: kept.update({c["TargetName"]: c["CredentialBlob"]}), CredDelete=lambda name, kind, flags: kept.pop(name)))
    k = Keychain(system="win32")
    assert k.read() == ""
    k.write(f"sam:{TOKEN}")
    assert k.read() == f"sam:{TOKEN}"
    k.clear()
    assert k.read() == ""


def test_with_nowhere_safe_it_is_not_kept(real):
    with pytest.raises(GitHubError) as e:
        Keychain(system="linux").write(f"sam:{TOKEN}")
    assert e.value.kind == "unsafe"


def test_removing_him_signs_out(monkeypatch, tmp_path):
    g, hub = signed_in()
    monkeypatch.setattr(mod, "GitHub", lambda: g)
    monkeypatch.setattr(removal.release, "ROOT", tmp_path)
    monkeypatch.setattr(removal.release, "installed", lambda root: {"version": "1.0.0"})
    monkeypatch.setattr(removal, "take_icon_away", lambda: None)
    assert removal.main(["--look"]) == 0 and g.login
    assert removal.main([]) == 0 and not g.login and hub.asked[-1][0].endswith("/revoke")
    monkeypatch.setattr(mod, "removed", lambda: 1 / 0)
    assert removal.main([]) == 0  # he can be removed whatever happens


# ---------- the step in the setup ----------
def at_the_step(monkeypatch, **kw):
    g, hub = account(**kw)
    monkeypatch.setattr("jarvis.welcome.accounts.threading.Thread", lambda target, args=(), **k: types.SimpleNamespace(start=lambda: target(*args)))
    return step.GitHubAccount(g), g, hub


def test_the_step(monkeypatch):
    a, g, _ = at_the_step(monkeypatch)
    a.look()
    assert a.state == "out" and not g.opened
    seen = []
    g._sleep = lambda s: seen.append((a.state, a.link, a.show_code))
    a.connect()
    assert seen[0] == ("waiting", DEVICE, "WDJB-MJHT") and g.opened == [DEVICE]
    assert a.state == "ready" and a.show_code == a.link == "" and g.login
    a.look()
    assert a.state == "ready"


def test_cancelling_the_step(monkeypatch):
    a, g, _ = at_the_step(monkeypatch)
    g._sleep = lambda s: a.cancel()
    a.connect()
    assert a.state == "out" and a.show_code == "" and not g.login


def test_github_being_down_only_says_so(monkeypatch):
    a, _, hub = at_the_step(monkeypatch)
    hub.down = True
    a.connect()
    assert a.state == "failed" and "later" in a.note


def test_the_step_is_left_out_when_it_cannot_work():
    cfg = load_config()
    cfg.raw["github"] = {"client_id": ""}
    assert step.account(cfg) is None
    cfg.raw["github"] = {"client_id": CLIENT}
    assert step.account(cfg).key == "github"


# ---------- by voice, and posting ----------
def test_signing_in_by_voice():
    r, said = make(), []
    r.github, _ = account()
    r.say = said.append
    assert "code on your display" in r.handle("Jarvis, sign in to GitHub")
    until(lambda: said)
    assert r.github.opened == [DEVICE] and said == ["You're signed in to GitHub, sir, as sam-made-up."]
    assert r.handle("Am I signed in to GitHub?") == "Yes, sir, as sam-made-up. I post nothing there without your yes."
    assert "already" in r.handle("sign me into my github account")
    assert "cancelled" in r.handle("Sign out of GitHub.") and not r.github.login
    assert "not signed in" in r.handle("log out of github")


def test_the_code_is_on_the_display():
    r = make()
    r.github, _ = account()
    waiting = threading.Event()
    r.github.wait = lambda code: waiting.wait(5) and "sam-made-up"
    r.handle("sign in to github")
    assert "WDJB-MJHT" in card(r) and DEVICE in card(r) and "public repositories" in card(r)
    waiting.set()


def test_no_sign_in_in_this_version():
    assert "can't sign in" in make().handle("sign in to GitHub")


@pytest.mark.parametrize("said", ["sign in to Toddle", "open GitHub", "sign the letter", "what is GitHub?"])
def test_other_things_are_left_alone(said):
    assert make().handle(said) is None


def test_a_yes_posts_it():
    r = make()
    r.github, hub = signed_in()
    r.after(ex("Search my email", steps=[CRASH]))
    shown = card(r)
    assert "sam-made-up" in shown and "press Create" not in shown and not hub.posted
    assert "number 41" in r.handle("yes") and not r.opened
    [sent] = hub.posted
    assert sent["title"] in shown and all(part in shown for part in sent["body"].split("\n\n") if not part.startswith("###"))
    assert r.sent[-1]["n"] == 41 and r.sent[-1]["state"] == "open"


def test_a_no_posts_nothing():
    r = make()
    r.github, hub = signed_in()
    r.after(ex("Search my email", steps=[CRASH]))
    r.handle("no")
    assert not hub.posted and not r.opened


def test_an_ended_sign_in_opens_the_form():
    r = make()
    r.github, hub = signed_in()
    r.after(ex("Search my email", steps=[CRASH]))
    hub.gone = True
    assert "has ended" in r.handle("yes") and filled(r)["title"].startswith("Problem")


def test_no_answer_is_not_taken_for_a_no():
    r = make()
    r.github, hub = signed_in()
    r.after(ex("Search my email", steps=[CRASH]))
    hub.down = True
    assert "can't tell" in r.handle("yes") and not r.opened and not r.sent
    hub.down = False
    assert "number 41" in r.handle("yes")


def test_without_a_display_it_is_always_the_form():
    r = make()
    r.github, hub = signed_in()
    r.after(ex("Search my email", steps=[CRASH]))
    r.stage = None
    r.handle("yes")
    assert r.opened and not hub.posted


def test_nothing_of_the_sign_in_is_in_what_he_keeps(tmp_path):
    r = make(path=tmp_path / "r.json")
    r.github, _ = signed_in()
    r.after(ex("Search my email", steps=[CRASH]))
    r.handle("yes")
    assert TOKEN not in (tmp_path / "r.json").read_text() + json.dumps(r.stage.cards)


# ---------- a report by someone who isn't signed in yet ----------
def not_yet():
    r, said = make(), []
    r.github, hub = account()
    r.say = said.append
    return r, hub, said


def test_a_yes_signs_in_and_then_posts_it():
    r, hub, said = not_yet()
    offer = r.after(ex("Search my email", steps=[CRASH]))
    assert "sign in to GitHub once" in offer and "use the form" in card(r)
    shown, go = card(r), threading.Event()
    r.github._sleep = lambda s: go.wait(5)
    assert "Type the code" in r.handle("yes") and not hub.posted and not r.opened
    assert r.github.opened == [DEVICE] and r.after(ex("You're useless")) is None  # one thing at a time
    go.set()
    until(lambda: said)
    [sent] = hub.posted
    assert "signed in" in said[0] and "number 41" in said[0] and not r.opened and r._held is None
    assert sent["title"] in shown and sent["body"] in shown  # word for word what they saw


def test_it_can_become_a_suggestion_while_they_sign_in():
    r, hub, said = not_yet()
    r.handle("Report that you should do Deezer")
    go = threading.Event()
    r.github._sleep = lambda s: go.wait(5)
    r.handle("yes")
    assert "post it as a suggestion" in r.handle("Oh, it's a suggestion") and not hub.posted
    go.set()
    until(lambda: said)
    assert [p["title"] for p in hub.posted] == ["Suggestion: You should do Deezer"] and "as a suggestion" in said[0]


def test_called_off_before_they_are_in():
    r, hub, said = not_yet()
    go = threading.Event()
    r.github._sleep = lambda s: go.wait(5)
    r.after(ex("Search my email", steps=[CRASH]))
    r.handle("yes")
    assert "won't post" in r.handle("Actually, don't post it")
    go.set()
    time.sleep(0.05)
    assert not hub.posted and not r.opened


def test_a_new_code_still_posts_it():
    r, hub, said = not_yet()
    go = threading.Event()
    r.github._sleep = lambda s: go.wait(5)
    r.after(ex("Search my email", steps=[CRASH]))
    r.handle("yes")
    r.handle("sign in to GitHub")
    go.set()
    until(lambda: said)
    assert len(hub.posted) == 1


def test_a_sign_in_that_fails_leaves_the_form():
    r, hub, said = not_yet()
    hub.answers = [{"error": "access_denied"}]
    r.after(ex("Search my email", steps=[CRASH]))
    r.handle("yes")
    until(lambda: said)
    assert "isn't sent yet" in said[0] and said[0].count("?") == 1 and not hub.posted
    assert "press Create" in r.handle("yes") and len(r.opened) == 1


def test_github_out_of_reach_leaves_the_form():
    r, hub, _ = not_yet()
    r.after(ex("Search my email", steps=[CRASH]))
    hub.down = True
    assert "Shall I open it as a form" in r.handle("yes") and "press Create" in r.handle("yes")


@pytest.mark.parametrize("said", ["use the form", "Open it in the browser instead", "No, without signing in", "I'd rather use the form"])
def test_the_form_is_there_for_who_wants_it(said):
    r, hub, _ = not_yet()
    r.after(ex("Search my email", steps=[CRASH]))
    assert "press Create" in r.handle(said) and len(r.opened) == 1 and not r.github.opened and not hub.asked
