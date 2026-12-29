"""No browser or input devices. A private message needs the same chat and the same words at Enter."""
from types import SimpleNamespace

import pytest

from jarvis.whatsapp import CHAT, FOCUS, OPEN, STATE, NotThere, WhatsApp, _flat

TEXT = "pizza or burgers?"
ID = "962795550101@c.us"


@pytest.mark.parametrize("change", ["group", "peer", "name", "box", "focus", "unknown", "ok"])
def test_the_last_check_before_enter(change):
    sent = []
    head = dict(exact=change != "name", group=change == "group")
    peer = "962795550102@c.us" if change == "peer" else ID
    state = dict(box="pizzaor burgers?" if change == "box" else TEXT, flat=_flat(TEXT), focused=True,
                 messages=[] if change == "unknown" else [{"id": f"false_{peer}_1"}])

    def evaluate(code):
        if code == FOCUS:
            return True
        if code.startswith(OPEN):
            return head
        assert code == STATE
        before = dict(state)
        if change == "focus":
            state["focused"] = False
        return before

    app = WhatsApp(None, sleep=lambda _: None)
    app._key = lambda *a, **kw: sent.append(a[1])
    app._gone = lambda *a, **kw: "delivered"
    go = lambda: app._enter(SimpleNamespace(eval=evaluate), TEXT, state, direct=ID, name="Mina")
    if change == "ok":
        assert go() == "delivered" and sent == ["Enter"]
    else:
        with pytest.raises(NotThere):
            go()
        assert not sent


@pytest.mark.parametrize("message,words,expected", [
    (f"true_{ID}_new", TEXT, "delivered"), (f"true_{ID}_old", TEXT, ""),
    (f"true_{ID}_new", TEXT + " and fries", ""), (f"false_{ID}_new", TEXT, ""),
    ("true_962795550102@c.us_new", TEXT, ""), ("true_12@g.us_new", TEXT, ""),
])
def test_only_a_new_matching_outgoing_bubble_counts(message, words, expected):
    old = {"id": f"true_{ID}_old"}
    def evaluate(code):
        if code == CHAT:
            return [(message, dict(own="delivered", text=words))]
        assert code == STATE
        return {"messages": [old, {"id": message}]}

    app = WhatsApp(None, sleep=lambda _: None, gone_seconds=0.002)
    app._odd = lambda *a: None
    assert app._gone(SimpleNamespace(eval=evaluate), TEXT, {"messages": [old]}, direct=ID) == expected


def test_an_answer_while_typing_vetoes_the_reminder():
    from jarvis.whatsapp import LIST
    from test_messages import chat

    state = dict(box=TEXT, flat=_flat(TEXT), focused=True, messages=[{"id": f"true_{ID}_1"}])
    row = {**chat("Mina", "maybe", 1), "id": ID}
    page = SimpleNamespace(eval=lambda code: {LIST: [row], FOCUS: True, STATE: state}[code])
    app = WhatsApp(None, sleep=lambda _: None)
    app._key = lambda *args, **kw: pytest.fail("nothing may go now")
    with pytest.raises(NotThere):
        app._enter(page, TEXT, state, direct=ID, name="Mina", still=lambda row: row["mine"])
