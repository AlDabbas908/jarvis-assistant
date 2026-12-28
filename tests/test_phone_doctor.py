"""A real loopback listener with a pretend Tailscale. No installs, network changes, speakers or devices."""
import json

import pytest

from jarvis.phone import CODE_SECONDS, Tailscale
from test_abilities import talk
from test_guide import everything
from test_phone import ME, NAME, ask, code_of, connected, phone
from test_phone_setup import MINE, Network


@pytest.mark.parametrize("phrase", ["Connect my phone", "My phone won't connect", "Why won’t my iPhone connect?",
                                    "My iPad isn't connecting", "I can't connect my tablet"])
def test_the_private_page_waits_for_a_yes_at_the_pc(everything, phone, phrase):
    everything.phone = phone
    question, _ = talk(everything, phrase)
    assert "Shall I set it up" in question and everything.actions.awaiting()
    assert phone.stage.card["private"] and phone._to_show(phone.stage.card) is None
    assert phone.server is None and phone.net.calls == [("status", "--json")] and not phone.file.exists()
    assert "Not ready" in phone.stage.card["text"] and "Not checked" in phone.stage.card["text"]
    talk(everything, "no")
    assert not everything.actions.awaiting() and phone.server is None
    talk(everything, phrase)
    said, _ = talk(everything, "yes")
    assert "camera" in said and code_of(phone) and ME not in said
    assert phone.server.server_address[0] == "127.0.0.1" and phone.port == 7443


def test_remote_or_scheduled_turns_cannot_approve_repairs(everything, phone):
    everything.phone = phone
    talk(everything, "connect my phone")
    everything.away_speaker = object()
    assert "at this computer" in everything.actions.answer_pending("yes")
    assert phone.server is None and not phone.net.web
    everything.away_speaker = None
    everything.on_schedule = True
    assert "at this computer" in phone.handle("connect my phone", everything._phone_fix)
    assert not everything.actions.awaiting()


def test_disabled_actions_explain_why_the_page_cannot_be_set_up(everything, phone):
    everything.actions = None
    assert "actions are off" in phone.handle("connect my phone", everything._phone_fix)
    assert not phone.net.web and phone.server is None


def test_a_yes_to_start_is_not_a_yes_to_serve(everything, phone):
    everything.phone = phone
    phone.net.state = "Stopped"
    run = phone.net.run

    def start(*args, **kwargs):
        if args == ("up",):
            phone.net.state = "Running"
            return 0, ""
        return run(*args, **kwargs)

    phone.net._run = start
    assert "turn it on" in talk(everything, "my iPad won't connect")[0]
    assert "Tailscale running — Off" in phone.stage.card["text"] and phone.net.state == "Stopped"
    assert "set it up" in talk(everything, "yes")[0]
    assert phone.net.state == "Running" and phone.server is None and everything.actions.awaiting()
    assert "on your iPad" in talk(everything, "yes")[0] and phone.net.web


def test_a_failed_start_is_checked_and_does_not_ask_in_a_loop(everything, phone):
    phone.net.state = "Stopped"
    phone.net._run = lambda *a, **kw: (1, "private details") if a == ("up",) else phone.net.run(*a, **kw)
    phone.handle("my phone won't connect", everything._phone_fix)
    assert "Turn it on" in everything.actions.answer_pending("yes")
    assert "private details" not in phone.stage.card["text"] and not everything.actions.awaiting()


def test_install_uses_the_existing_offer_and_keeps_its_licence_note(everything, phone, monkeypatch):
    monkeypatch.setattr(Tailscale, "program", staticmethod(lambda: None))
    everything.phone, phone.stage, phone.net = phone, everything.stage, Tailscale()
    phone.install = everything.apps.offer
    everything.apps.installer.tool = lambda: "winget"
    said, _ = talk(everything, "my phone won't connect")
    assert "Shall I install it" in said and everything.actions.awaiting()
    assert "licence" in phone.stage.card["text"] and "Missing" in phone.stage.card["text"]
    talk(everything, "no")
    assert phone.server is None


def test_login_then_a_recheck_for_the_right_device(phone):
    phone.net.state = "NeedsLogin"
    assert "sign in" in phone.handle("My iPad won't connect")
    assert "Signed out" in phone.stage.card["text"] and "on your iPad" in phone.stage.card["text"]
    phone.net.state = "Running"
    phone.net.names = False
    assert "MagicDNS" in phone.handle("check again") and "admin/dns" in phone.stage.card["text"]
    assert phone.stage.card["title"] == "Your iPad" and phone.server is None
    phone.stage.card = {"key": "another"}
    assert phone.handle("check again") is None
    phone.handle("my phone won't connect")
    now = phone.clock()
    phone.clock = lambda: now + CODE_SECONDS + 1
    assert phone.handle("check again") is None


def test_daemon_failure_is_not_an_install_prompt(phone):
    phone.net = Tailscale(lambda *a: (1, "private details"))
    assert "didn't answer" in phone.handle("my phone won't connect")
    assert "No response" in phone.stage.card["text"] and "private details" not in phone.stage.card["text"]


def test_the_spoken_recheck_follows_the_display_through_setup(everything, phone):
    everything.phone, phone.stage, phone.net = phone, everything.stage, Network()
    phone.net.state = "NeedsLogin"
    assert "sign in" in talk(everything, "my iPad won't connect")[0]
    phone.net.state = "Running"
    assert "Shall I set it up" in talk(everything, "check again")[0]
    assert "can't see your iPad" in talk(everything, "yes")[0]
    phone.net.peers = [MINE]
    assert "camera" in talk(everything, "check again")[0]
    assert phone.stage.card["title"] == "Your iPad" and phone.stage.card["private"]
    status, body, _ = ask(phone, "POST", "/api/pair", {"code": code_of(phone), "device": "iPad"}, User_Agent="iPad")
    assert status == 200
    assert ask(phone, "GET", "/api/state", Authorization="Bearer " + json.loads(body)["key"])[0] == 200
    assert "can reach me" in talk(everything, "check again")[0]
    assert "qr" not in phone.stage.card and phone.stage.card["private"]


def test_only_our_own_online_mobile_devices_count(phone):
    phone.net = Network()
    phone.net.peers = [{**MINE, "Online": False}, {**MINE, "UserID": 8}, {**MINE, "OS": "windows"}]
    said = phone.handle("connect my phone")
    assert "can't see" in said and ME not in said
    assert "Not seen" in phone.stage.card["text"] and "qr" not in phone.stage.card and not phone._codes
    assert "Turn on" in said
    phone.net.peers = []
    assert "Sign in" in phone.handle("check again")
    phone.net.peers.append(MINE)
    assert "camera" in phone.handle("check again") and code_of(phone)


def test_a_saved_pairing_is_not_a_live_page(phone):
    phone.clock = lambda: 0
    key = connected(phone)
    assert ask(phone, "GET", "/api/state")[0] == 401
    assert "is paired" in phone.handle("my phone won't connect")
    assert "Not open" in phone.stage.card["text"] and "qr" not in phone.stage.card
    assert ask(phone, "GET", "/api/state", **key)[0] == 200
    assert "can reach me" in phone.handle("check again")
    assert "Page open on your phone — Open" in phone.stage.card["text"] and not phone._codes
    assert "can reach me" not in phone.handle("my iPad won't connect")
    phone.shut(phone.phones[0]["key"])
    assert "is paired" in phone.handle("my phone won't connect")


def test_repair_preserves_pairings_and_leaves_other_pages_alone(everything, phone):
    key = connected(phone)
    taken = {f"{NAME}:7443": "http://127.0.0.1:3000"}
    phone.net.web = dict(taken)
    assert "set it up" in phone.handle("my phone won't connect", everything._phone_fix)
    assert phone.net.web == taken
    assert "paired" in everything.actions.answer_pending("yes")
    assert phone.port == 7444 and taken.items() <= phone.net.web.items()
    assert "old address" in phone.stage.card["text"] and f"https://{NAME}:7444" in phone.stage.card["text"]
    assert code_of(phone) and phone.stage.card["qr"]
    assert ask(phone, "GET", "/api/state", **key)[0] == 200


def test_changing_accounts_while_asking_does_not_discard_devices(everything, phone):
    connected(phone)
    phone.net.web.clear()
    phone.handle("my phone won't connect", everything._phone_fix)
    phone.net.login = "else@example.com"
    assert "Switch back" in everything.actions.answer_pending("yes")
    assert not phone.net.web and phone.phones and phone.login == ME


@pytest.mark.parametrize("path,https", [("/other", True), ("/", False)])
def test_a_subpath_or_an_http_route_is_not_the_private_home_page(path, https):
    config = {"Web": {f"{NAME}:7443": {"Handlers": {path: {"Proxy": "http://127.0.0.1:8080"}}}},
              "TCP": {"7443": {"HTTPS": https}}}
    net = Tailscale(lambda *a: (0, json.dumps(config)))
    assert net._free(NAME, 8080) == (7444, False)


def test_a_failed_repair_does_not_display_raw_command_output(everything, phone):
    phone.net.refuse = "untrusted output https://example.com/other"
    phone.handle("my phone won't connect", everything._phone_fix)
    assert "couldn't share" in everything.actions.answer_pending("yes")
    assert "untrusted" not in phone.stage.card["text"] and not phone._codes


def test_check_again_after_scanning_requires_the_authenticated_page(phone):
    key = connected(phone)
    assert "is paired" in phone.handle("check again")
    assert ask(phone, "GET", "/api/state", **key)[0] == 200
    assert "can reach me" in phone.handle("check again")
    assert phone.handle("check again") is None


def test_the_listener_has_to_answer_before_the_code_is_shown(phone, monkeypatch):
    monkeypatch.setattr("jarvis.phone_doctor._answers", lambda port: False)
    assert "isn't answering" in phone.connect()
    assert "Not ready" in phone.stage.card["text"] and not phone._codes


@pytest.mark.parametrize("text", ["Check my phone", "My phone won't connect to WiFi", "Tell Jamie my phone won't connect",
                                  "Check again", "Check my phone messages", "Connect to my phone"])
def test_unrelated_requests_are_left_alone(phone, text):
    assert phone.handle(text) is None and not phone.net.calls


def test_locking_before_the_yes_stops_the_repair(everything, phone, monkeypatch):
    everything.phone = phone
    talk(everything, "connect my phone")
    monkeypatch.setattr(everything.actions, "_locked", lambda: True)
    assert "at this computer" in everything.actions.answer_pending("yes")
    assert phone.server is None and not phone.net.web
