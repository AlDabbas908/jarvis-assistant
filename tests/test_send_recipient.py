"""An approval is for the contact that was read back, through the last file and the final words."""
import json
from pathlib import Path

import pytest
from test_messages import FakeWhatsApp, chat, make, say

from jarvis.actions.pc import NotSent
from jarvis.errand_post import Post, same_chat
from jarvis.whatsapp import ChatName
from jarvis.whatsapp_files import PartlyGone


def desk(tmp_path):
    name = ChatName("Luma Ray", "chat-72@lid")
    wa = FakeWhatsApp(people=[name])
    wa.chats = [dict(chat(str(name)), id=name.chat_id)]
    return make(tmp_path, whatsapp=wa), wa


@pytest.mark.parametrize("files", [[], ["Notes.txt"]])
@pytest.mark.parametrize("change", ["different person", "group", "same"])
def test_a_job_keeps_the_chat_that_was_picked_even_after_reload(tmp_path, files, change):
    r, wa = desk(tmp_path)
    to = json.loads(json.dumps(Post(r, None).whom("whatsapp", "Luma Ray")))["to"]
    if change == "same":
        assert r.messages.send_kept(to, "At six", files=files) == "delivered"
        assert [v for _, v in wa.sent] == [*map(Path, files), "At six"]
        return
    wa.chats[0].update(id="chat-73@lid", group=change == "group")
    with pytest.raises(NotSent):
        r.messages.send_kept(to, "At six", files=files)
    assert wa.sent == []


def test_the_second_attachment_cannot_follow_a_reused_name(tmp_path):
    r, wa = desk(tmp_path)
    to = r.messages.whose("Luma Ray")
    first = wa.send_file_to

    def changed(*args, **kwargs):
        got = first(*args, **kwargs)
        wa.chats[0]["id"] = "chat-73@lid"
        return got

    wa.send_file_to = changed
    with pytest.raises(PartlyGone):
        r.messages.send_kept(to, "At six", files=["Map.txt", "Notes.txt"])
    assert wa.sent == [("Luma Ray", Path("Map.txt"))]


def test_the_confirmed_chat_is_still_pinned_when_whatsapp_is_ready(tmp_path):
    r, wa = desk(tmp_path)
    calls, deliver = [], wa.send_to

    def sent(*args, **kwargs):
        calls.append(kwargs["still"](wa.chats[0]) and not kwargs["still"](dict(wa.chats[0], id="chat-73@lid")))
        return deliver(*args, **kwargs)

    wa.send_to = sent
    say(r, "whatsapp", "Luma Ray")
    assert not wa.sent
    r.answer_pending("yes")
    assert calls == [True] and len(wa.sent) == 1


def test_a_job_knows_the_same_person_again_once_they_were_written_to(tmp_path):
    """Their chat's id is only known the first time. A yes given for them, and what they were sent, still count after that."""
    r, _ = desk(tmp_path)
    post = Post(r, None)
    first = post.whom("whatsapp", "Luma Ray")
    say(r, "whatsapp", "Luma Ray")
    r.answer_pending("yes")
    again = post.whom("whatsapp", "Luma Ray")
    assert first["key"] == again["key"] and same_chat(first, again)
    assert not same_chat(first, dict(first, to=dict(first["to"], chat_id="chat-73@lid")))
