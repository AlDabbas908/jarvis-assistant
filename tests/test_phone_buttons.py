"""A press is an ordinary phone turn. Only the paired pages can change the list."""
import json
from datetime import timedelta

import pytest
import together
from test_phone import ask, connected, jarvis, line, lines, phone, words
from test_phone_network import item


def state(p, key):
    return json.loads(ask(p, "GET", "/api/state", **key)[1])["buttons"]


def edit(p, key, how="add", **more):
    row = {"revision": state(p, key)["revision"], "do": how, **more}
    status, body, _ = ask(p, "POST", "/api/buttons", row, **key)
    return status, json.loads(body)


def button(p, key, text, label=""):
    status, data = edit(p, key, text=text, label=label)
    assert status == 200, data
    return data["items"][-1]


def press(p, key, row, token="a", **more):
    body = item(p, token, row["text"], button=row["id"], **more)
    code, data, _ = ask(p, "POST", "/api/outbox", body, X_Voice="off", **key)
    assert code == 200
    return lines(data)


def test_eight_on_both_pages_and_after_restart(phone, tmp_path, monkeypatch):
    key = connected(phone)
    pad = {"Authorization": "Bearer " + phone.let_in(phone.new_code(), "iPad")}
    old = state(phone, key)
    rows = [button(phone, key, "Open app " + str(i), "App " + str(i)) for i in range(8)]
    assert state(phone, pad)["items"] == rows
    assert edit(phone, key, text="a ninth")[0] == 400
    assert edit(phone, pad, "move", id=rows[7]["id"], to=0)[0] == 200
    assert edit(phone, key, "move", id=rows[1]["id"], to=-1)[0] == 400
    assert edit(phone, key, "rename", id=rows[7]["id"], label="Home")[0] == 200
    assert edit(phone, key, "move", revision=old["revision"], id=rows[7]["id"], to=4)[0] == 409
    assert edit(phone, key, "delete", id=rows[7]["id"])[0] == 400
    actual = state(phone, pad)["items"]
    assert actual == [dict(rows[-1], label="Home"), *rows[:-1]]
    assert line(tmp_path).buttons.items == actual
    monkeypatch.setattr("jarvis.phone_buttons.save_private", lambda *a: (_ for _ in ()).throw(OSError()))
    assert edit(phone, pad, "move", id=rows[1]["id"], to=0)[0] == 503
    assert state(phone, key)["items"] == actual


def test_only_paired_pages(phone):
    key = connected(phone)
    shortcut = json.loads(phone.button.new_key(phone.phones[0]["key"]))
    other = {"Authorization": "Bearer " + shortcut["key"]}
    for headers, status in (({}, 401), (other, 401), (dict(key, Origin=None), 403), (dict(key, Origin="https://bad.example.com"), 403),
                            (dict(key, Tailscale_User_Login="other@example.com"), 403), (dict(key, Tailscale_Funnel_Request="1"), 403)):
        assert ask(phone, "POST", "/api/buttons", {"do": "add", "text": "Hi"}, **headers)[0] == status
    assert ask(phone, "GET", "/api/state", **other)[0] == 401
    assert not phone.buttons.items
    for text in ("", " ", "x" * 241, "yes", "no", "send it", "ok", "yes please", "submit it", "go ahead", "a\nb", ["bad"]):
        assert edit(phone, key, text=text)[0] == 400
    phone.buttons.enabled = False
    assert state(phone, key) is None
    assert ask(phone, "POST", "/api/buttons", {"do": "add"}, **key)[0] == 403


def test_press_and_retry_never_run_the_words_twice(phone):
    key = connected(phone)
    calls = []
    phone.answer = lambda text, sound: calls.append(text)
    row = button(phone, key, "Lock my PC", "Good night")
    first = press(phone, key, row)
    assert press(phone, key, row) == first
    assert "Already pressed" in str(press(phone, key, row, "b"))
    assert calls == ["Lock my PC"]
    now = phone.clock()
    phone.clock = lambda: now + 2
    assert "Already pressed" in str(press(phone, key, row, "b"))
    assert "changed" in str(press(phone, key, dict(row, text="Something else"), "c"))
    press(phone, key, row, "d")
    phone.buttons.drop({row["id"]})
    assert "changed" in str(press(phone, key, row, "e"))
    assert calls == ["Lock my PC", "Lock my PC"]


def test_only_a_hint_once_without_storing_a_history(phone, tmp_path):
    key = connected(phone)
    for text in ["yes", "Send a message", "Text Noa at 079 555 0100", "What time is it and buy a book"]:
        assert not any(phone.buttons.suggest(text) for _ in range(4))
    for n in range(4):
        data = ask(phone, "POST", "/api/outbox", item(phone, str(n)), **key)[1]
        assert ("suggest" in str(data)) == (n == 2)
    assert not phone.buttons.items and "What time" not in phone.buttons.file.read_text()
    again = line(tmp_path)
    assert not any(again.buttons.suggest("What day is it?") for _ in range(4))


@pytest.mark.usefixtures("on_a_pc")
def test_shutdown_still_waits_even_with_always_allow(jarvis):
    b, key = jarvis.brain, jarvis.key
    b.always_allow._begin(timedelta(minutes=1))
    p = b.phone
    got = press(p, key, button(p, key, "Shut down my PC", "Night"))
    assert "Shut down the PC?" in words(got)[0] and b.actions.awaiting() and b.always_allow.on
    assert not jarvis.done.calls
    question, = [e["said"]["question"] for e in got if e.get("said", {}).get("question")]
    ask(p, "POST", "/api/outbox", item(p, "b", "no", question=question), X_Voice="off", **key)
    assert not b.actions.awaiting() and not jarvis.done.calls
    b.always_allow.turn_off()


@pytest.mark.parametrize("question,text,how", [("Empty the Recycle Bin?", "Empty it", {}), ("Delete these 3 files?", "Delete the files", {}),
                                               ("Install the update?", "you do it", {"lightly": "any"}), ("Cancel padel on Sunday?", "Cancel padel", {})])
def test_a_second_press_is_no_yes(jarvis, question, text, how):
    b, key, p, ran = jarvis.brain, jarvis.key, jarvis.brain.phone, []
    row, instant = button(p, key, text), b._instant
    b._instant = lambda said: b._did(said, b.actions._ask(question, lambda: ran.append(1) or "Done.", **how), "stand-in", "confirmation") \
        if said == "please do the thing" else instant(said)
    got = lines(ask(p, "POST", "/api/outbox", item(p, "a", "please do the thing"), X_Voice="off", **key)[1])
    shown, = [e["said"]["question"] for e in got if e.get("said", {}).get("question")]
    press(p, key, row, token="c", question=shown)
    assert not ran


def test_disallowed_on_a_phone_stays_disallowed(jarvis):
    p, key = jarvis.brain.phone, jarvis.key
    text = "Start typing"
    row = button(p, key, text)
    assert words(press(p, key, row)) == words(jarvis.say(text))
    assert "only take dictation at the computer" in words(jarvis.say(text))[0]


def test_remove_via_page_is_a_real_question(jarvis):
    b, key = jarvis.brain, jarvis.key
    p = b.phone
    first, other = button(p, key, "What day is it?"), button(p, key, "What time is it?")
    for token, answer in (("a", "no"), ("c", "yes")):
        body = item(p, token, "Take that button off", remove=first["id"])
        got = lines(ask(p, "POST", "/api/outbox", body, X_Voice="off", **key)[1])
        question, = [e["said"]["question"] for e in got if e.get("said", {}).get("question")]
        assert b.actions.awaiting() and state(p, key)["items"] == [first, other]
        reply = item(p, chr(ord(token) + 1), answer, question=question)
        ask(p, "POST", "/api/outbox", reply, X_Voice="off", **key)
    assert state(p, key)["items"] == [other]


def test_words_in_context_and_known_delete(tmp_path, monkeypatch):
    b, _ = together.everything(tmp_path, monkeypatch)
    say = lambda text: together.owner(b, text)
    assert "connected phone" in say("Put 'lock my PC' on my phone")
    together.with_phone_buttons(b)
    assert "Added" in say("Put ‘lock my PC’ on my phone called Night")
    assert "Added" in say("Put what time is it on my phone")
    assert "Moved" in say("Move phone button Night to 2")
    assert b.phone.buttons.items[-1]["label"] == "Night"
    assert "Remove this button" in say("Take that button off")
    assert b.actions.awaiting()
    say("no")
    assert len(b.phone.buttons.items) == 2
    assert "Remove this button" in say("Remove phone button Night")
    say("yes")
    rows = b.known.rows("phone_buttons")["rows"]
    assert len(rows) == 1 and "what time" in rows[0]["text"]
    assert b.known.delete("phone_buttons", [rows[0]["id"]])["ok"]
    assert not b.phone.buttons.items and not b.known.rows("phone_buttons")["rows"]
    for text in ("Put my physics IA on my phone", "Set up my iPhone button", "Use my phone as a remote", "Press the button", "Send my physics IA to my phone"):
        assert b.phone.buttons.handle(b, text) is None


@pytest.mark.parametrize("phrase,kind", [("Message Noa that I arrived", "message"), ("Delete my old calendar entry", "delete"),
                                         ("Buy a pencil", "screen"), ("Submit the form", "screen")])
def test_saved_words_give_no_permission_even_to_a_background_job(jarvis, monkeypatch, phrase, kind):
    # Stand in for the planner and the app. Use the actual runner question
    # and always-allow decision, with no way to act on the computer.
    b, key = jarvis.brain, jarvis.key
    ran, handed_on = [], []
    b.always_allow._begin(timedelta(minutes=1))

    def plan(text):
        assert text == phrase
        handed_on.extend(b.always_allow.said())
        b.actions._plain = True
        question = b.actions._ask("Shall I go ahead?", lambda: ran.append(text), allow=kind)
        return b._did(text, question, "stand-in", "confirmation")

    monkeypatch.setattr(b, "_instant", plan)
    try:
        got = press(b.phone, key, button(b.phone, key, phrase))
        assert "Shall I go ahead?" in words(got) and b.actions.awaiting()
        assert not ran and not handed_on
    finally:
        b.always_allow.turn_off()


def test_private_requests_never_teach_a_phone_button(phone):
    from types import SimpleNamespace

    key = connected(phone)
    phone.record = SimpleNamespace(on=True, revision=0)
    for n in range(3):
        data = ask(phone, "POST", "/api/outbox", item(phone, str(n)), X_Voice="off", **key)[1]
        assert b'"suggest"' not in data
    assert not phone.buttons.counts and not phone.buttons.file.exists()
