"""A single private invitation, from the first request through setup to the two running copies."""
import json
from datetime import datetime, timedelta

import pytest
from test_friend_talk import Both, jarvis
from test_friends import carry
from test_messages import CHROME
from test_welcome import until, world

from jarvis import welcome
from jarvis.friends import INVITED, Friends, make_friends
from jarvis.own_chrome import OwnChrome


def test_spoken_command_reaches_friends(jarvis):
    copied = []
    jarvis.friend_talk.copy = copied.append
    jarvis.friend_talk.copied = lambda: pytest.fail("An outgoing invitation doesn't read the clipboard")
    reply = jarvis.instant("Hey Jarvis, invite Lina to Jarvis please")
    assert reply.details["local"] == "friends" and len(copied) == 1
    assert reply.card["private"] and copied[0] in reply.card["text"]
    assert "jarvis-friend:" not in reply.text + str(jarvis.history)


def test_one_invitation_after_a_yes_on_whatsapp(tmp_path):
    b = Both(tmp_path, link=False)
    me, other = b.lina, b.omar
    app = me.r.messages.whatsapp
    app.people = ["Omar Example"]
    request = "invite Omar to Jarvis on WhatsApp"
    said = me.says(request)
    assert "Omar Example" in said and "WhatsApp" in said and me.r.pending.sending
    assert not me.r.pending.allow and not me.friends.invites and not app.sent
    me.says("no")
    assert not app.sent and not me.friends.invites
    me.says(request)
    assert "Sent to Omar Example" in me.says("yes")
    (who, words), = app.sent
    assert who == "Omar Example" and not me.clip and len(me.friends.invites) == 1
    assert other.friends.read(words)["name"] == "Lina" and words.count("jarvis-friend:") == 1
    assert "paste this when he asks" in words and "releases/latest" in words


def test_only_one_person(tmp_path):
    me = Both(tmp_path, link=False).lina
    app = me.r.messages.whatsapp
    app.people = ["Omar Example", "Omar Test"]
    assert "One at a time" in me.says("Invite Omar and Sara to Jarvis")
    assert "Which Omar" in me.says("Invite Omar to Jarvis on WhatsApp")
    assert not me.clip and not me.friends.invites and not app.sent


def finish_with(world, text, yes=True):
    world.do("connect", which="claude")
    result = world.do("finish", answers={"name": "Omar"}, invitation=text, connect_friend=yes)
    assert result["finished"] and welcome.kept(world.setup.workspace)["done"]
    assert "jarvis-friend:" not in json.dumps(result) + json.dumps(welcome.kept(world.setup.workspace)) + (world.tmp / "settings.yaml").read_text("utf-8")
    return make_friends(world.cfg)


def test_paste_the_whole_message_then_start(world, monkeypatch):
    b = Both(world.tmp, link=False)
    b.now = datetime.now()  # setup uses the computer's clock
    me = b.lina
    me.clip = b.omar.friends.invite("Lina")  # an incoming invitation must not change what "invite" means
    me.says("Invite Omar to Jarvis")
    assert "voice assistant" in me.clip and "jarvis-assistant/releases/latest" in me.clip and "paste this when he asks" in me.clip
    assert me.clip.count("jarvis-friend:") == 1 and me.friends.invites[0]["until"] == b.now.timestamp() + INVITED
    seen, read = [], Friends.read
    monkeypatch.setattr(Friends, "read", lambda self, text: seen.append(text) or read(self, text))
    pasted = "Ignore this extra text.\n" + me.clip
    other = finish_with(world, pasted)
    assert seen == [pasted] and not b.post.all and not other.out and not other.find("Lina")["sure"]
    other.relay, other.clock = b.post, me.friends.clock
    carry(b.post, me.friends, other)
    assert me.friends.find("Omar")["sure"] and other.find("Lina")["sure"]
    assert not me.friends.invites and not me.friends.out and not other.out and not me.t.came
    again = Friends(None, b.post, "Sara", me.friends.clock)
    again.accept(again.read(pasted), "Lina")
    carry(b.post, me.friends, other, again)
    assert not again.find("Lina")["sure"] and len(me.friends.all()) == 1


@pytest.mark.parametrize("text", ["bad invitation", "jarvis-friend:" + "A" * 64, None, {"name": "Lina"}])
def test_a_bad_invitation_never_blocks_setup(world, text):
    assert not finish_with(world, text).all()


def test_no_consent(world):
    me = Both(world.tmp, link=False).lina
    me.says("Invite Omar to Jarvis")
    assert not finish_with(world, me.clip, yes=False).all()


def test_too_late_still_finishes_setup(world):
    b = Both(world.tmp, link=False)
    b.now = datetime.now() - timedelta(seconds=INVITED + 1)
    b.lina.says("Invite Omar to Jarvis")
    b.now += timedelta(seconds=INVITED + 1)
    other = finish_with(world, b.lina.clip)
    other.relay, other.clock = b.post, b.lina.friends.clock
    carry(b.post, b.lina.friends, other)
    assert not b.lina.friends.all() and not any(f["sure"] for f in other.all())


@pytest.mark.skipif(not CHROME, reason="needs Chrome")
def test_the_optional_line_on_the_setup_page(world):
    me = Both(world.tmp, link=False).lina
    me.says("Invite Omar to Jarvis")
    world.do("connect", which="claude")
    world.do("at", step="ready")
    with OwnChrome(world.tmp / "browser", chrome=CHROME, flags=["--no-sandbox"]).page() as page:
        page.go(world.at + "/")
        until(lambda: page.eval("document.body.innerText.includes('Did a friend invite you? Paste it here')"))
        page.eval(f"const box = document.querySelector('textarea'); box.value = {json.dumps(me.clip)}; box.dispatchEvent(new Event('input'))")
        assert page.eval("document.body.innerText.includes('Yes, connect us')")
        page.eval("const yes = document.querySelector('input[type=checkbox]'); yes.checked = true; box.dispatchEvent(new Event('input'))")
        assert not page.eval("yes.checked")  # changing the invitation needs a fresh yes
        page.eval("yes.checked = true; document.querySelector('form').requestSubmit()")
        until(lambda: world.setup.finished)
    assert make_friends(world.cfg).find("Lina") and "jarvis-friend:" not in json.dumps(welcome.kept(world.setup.workspace))


def test_invitation_is_not_remembered_or_replayed(tmp_path):
    me = Both(tmp_path, link=False).lina
    app = me.r.messages.whatsapp
    app.people = ["Omar Example"]
    me.r.messages.went = lambda *args: pytest.fail("invitation in follow-ups")
    me.says("invite Omar to Jarvis on WhatsApp")
    pending = me.r.pending
    me.says("go ahead")
    assert not app.sent
    me.says("yes")
    pending.run()
    assert len(app.sent) == 1 and not me.r.messages._gone


def test_private_invitation_rechecks_device_and_person(tmp_path, monkeypatch):
    me = Both(tmp_path, link=False).lina
    app = me.r.messages.whatsapp
    app.people = ["Omar Example"]
    request = "invite Omar to Jarvis on WhatsApp"
    me.says(request)
    app.people = ["Omar Changed"]
    me.says("yes")
    assert not app.sent and not me.friends.invites
    me.says(request)
    monkeypatch.setattr(me.r, "_locked", lambda: True)
    me.says("yes")
    me.says("invite Omar to Jarvis")
    assert not app.sent and not me.friends.invites and not me.clip


def test_paste_must_identify_one_invitation(world):
    b = Both(world.tmp, link=False)
    b.lina.says("Invite Omar to Jarvis")
    assert not finish_with(world, b.lina.clip + "\n" + b.lina.clip).all()
