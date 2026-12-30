"""Only a paired page can deliver its own waiting text. All traffic here is loopback."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from jarvis.phone import PAGES
from jarvis.phone_outbox import OLD
from test_phone import ask, connected, line, phone
from test_phone_patience import node

ROOT = Path(__file__).resolve().parents[1] / "jarvis" / "hud" / "static" / "phone"


@pytest.fixture
def box(phone):
    got = []
    phone.answer = lambda text, sound: got.append(text)
    key = connected(phone)

    def post(**fields):
        body = {"id": "a" * 32, "made": int(phone.clock() * 1000), "waiting": True, "text": "What time is it?", **fields}
        return ask(phone, "POST", "/api/outbox", body, **key)

    return post, got, key


def test_once_even_when_two_tabs_retry_and_he_restarts(box, phone, tmp_path):
    post, got, key = box
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(lambda _: post(), range(2)))
    assert len(got) == 1 and any(b'"received": true' in data for _, data, _ in both)
    assert got[0] not in phone.file.read_text(encoding="utf-8")
    again = line(tmp_path, answer=lambda *a: got.append(a))
    again.listen()
    try:
        status, data, _ = ask(again, "POST", "/api/outbox", {"id": "a" * 32, "made": 123, "text": "What time is it?", "waiting": True}, **key)
        assert status == 200 and json.loads(data)["received"] and len(got) == 1
    finally:
        again.close()


@pytest.mark.parametrize("text,age", [("What time is it?", OLD + 1), ("What is on my calendar?", -300),
                                     ("Send a message to Alex", 0), ("Buy a book", 0), ("Delete the draft", 0),
                                     ("Submit my essay", 0), ("Find a book and buy it", 0), ("Post this to the group", 0)])
def test_fresh_consent_for_an_action_or_an_old_question(box, phone, text, age):
    post, got, _ = box
    row = dict(text=text, made=int((phone.clock() - age) * 1000))
    status, data, _ = post(**row)
    assert status == 409 and not got
    ticket = json.loads(data)["ticket"]
    assert post(**{**row, "text": "Buy something else", "yes": ticket})[0] == 409 and not got
    ticket = json.loads(post(**row)[1])["ticket"]
    assert post(**row, yes=ticket)[0] == 200 and got == [text]
    assert post(**row, yes=ticket)[0] == 200 and got == [text]


def test_consent_expires_and_is_bound_to_one_phone(box, phone):
    post, got, _ = box
    now = phone.clock()
    row = dict(text="Buy a book", made=int(now * 1000))
    ticket = json.loads(post(**row)[1])["ticket"]
    other = "Bearer " + phone.let_in(phone.new_code(), "iPhone")
    status, _, _ = ask(phone, "POST", "/api/outbox", dict(row, id="a" * 32, waiting=True, yes=ticket), Authorization=other)
    assert status == 409 and not got
    phone.clock = lambda: now + 125
    assert post(**row, yes=ticket)[0] == 409 and not got


def test_no_old_yes_and_no_voice_or_broken_records(box):
    post, got, _ = box
    for word in ("yes", "no", "go ahead"):
        assert "repeat" in json.loads(post(text=word)[1])
    for bad in ({"text": ""}, {"text": "a" * 20_001}, {"photo": "x"}, {"sound": "x"}, {"id": "../file"}, {"made": None}):
        assert post(**bad)[0] == 400
    assert not got


def test_connection_and_origin_checks_and_receipt_failure(box, phone, monkeypatch):
    post, got, key = box
    for headers, status in [({}, 401), ({**key, "Origin": None}, 403), ({**key, "Tailscale_User_Login": "other@example.com"}, 403),
                            ({**key, "Tailscale_Funnel_Request": "true"}, 403)]:
        assert ask(phone, "POST", "/api/outbox", {"text": "Hello"}, **headers)[0] == status
    with monkeypatch.context() as m:
        m.setattr(phone, "_save", lambda: (_ for _ in ()).throw(OSError()))
        assert post()[0] == 503 and not got
    assert post()[0] == 200 and len(got) == 1


def test_live_text_is_not_run_again_when_the_connection_breaks(box):
    post, got, _ = box
    assert post(waiting=False, text="Buy a book")[0] == 200
    assert json.loads(post(text="Buy a book")[1])["received"] and got == ["Buy a book"]


def test_only_static_page_cached_and_access_refusals_pass_through():
    worker = (ROOT / "sw.js").read_text(encoding="utf-8")
    paths = json.loads(re.search(r"const ASSETS = (\[.*?\]);", worker, re.S)[1])
    assert set(paths) == set(PAGES) - {"/sw.js"}
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    resources = set(re.findall(r'<(?:script|link) [^>]*?(?:src|href)="(/[^"]+)"', html))
    assert resources and resources <= set(paths)
    assert not any(path.endswith(".shortcut") for path in paths)
    assert node("""
const events = {}, self = { location: { origin: 'https://example.com' }, addEventListener(k, f) { events[k] = f; } };
const caches = { open: async () => ({ match: async name => name }) };
let answer, fetch = async () => { throw Error(); };
""" + worker + """
function get(path, method='GET') {
  answer = 'pass';
  events.fetch({ request: new Request('https://example.com'+path, { method }), respondWith(v) { answer=v; } });
  return answer;
}
(async () => {
  const results = [await get('/?pair=abc'), await get('/phone.js'), await get('/api/state'), await get('/api/outbox','POST')];
  fetch = async () => ({ status:403 });
  results.push((await get('/')).status);
  console.log(JSON.stringify(results));
})();
""") == ["/", "/phone.js", "pass", "pass", 403]


def test_waiting_on_the_phone_reload_delete_and_reconnect():
    code = (ROOT / "outbox.js").read_text(encoding="utf-8")
    assert node("""
const window = { addEventListener() {} }, kept = {key:"page"}, now = {state:"lost"}, shot = {pics:[]};
const localStorage = Object.create({ setItem(k,v){ this[k]=v; }, getItem(k){return this[k]}, removeItem(k){delete this[k]} });
const element = () => ({ append(){}, replaceChildren(){} }), $ = element;
const document = { createElement: element, createTextNode: String };
const seeing = () => false, asked = [], ask = async row => asked.push(row);
""" + code + """
(async () => {
  now.two = [];
  await outbox.open(kept.key);
  outbox.keep('one'); outbox.keep('two');
  const first = outbox.list()[0]; outbox.remove(first.id);
  await outbox.open(kept.key);
  const before = [outbox.list().length, asked.length];
  now.state = 'ready'; outbox.next(); outbox.next();
  await outbox.received(asked[0].id, Response.json({received:true}));
  console.log(JSON.stringify([...before,asked.length,asked[0].waiting,outbox.list().length]));
})();
""") == [1, 0, 1, True, 0]


@pytest.mark.parametrize("reply", ["hand it in", "submit it now", "send it now"])
def test_old_approval_cannot_get_a_replay_ticket(box, reply):
    post, got, _ = box
    status, data, _ = post(text=reply)
    assert status == 409 and "repeat" in json.loads(data) and not got


def test_question_with_a_second_command_needs_a_tap(box):
    post, got, _ = box
    status, data, _ = post(text="What time is it and turn off my computer")
    assert status == 409 and "ticket" in json.loads(data) and not got


def test_a_live_message_goes_through_whatever_the_phones_clock_says(box, phone):
    post, got, _ = box
    for n, off in enumerate((-3600, 3600)):  # the phone's clock is an hour ahead, or behind
        status, _, _ = post(id=f"{n:032x}", text="yes", made=int((phone.clock() - off) * 1000), waiting=False)
        assert status == 200 and len(got) == n + 1


def test_receipts_are_kept_within_bounds(box, phone, monkeypatch):
    from jarvis import phone_outbox

    monkeypatch.setattr(phone_outbox, "KEPT", 3)
    post, got, _ = box
    for n in range(5):
        post(id=f"{n:032x}", made=int(phone.clock() * 1000), waiting=False)
    assert len(got) == 5 and phone.phones[0]["received"] == [f"{n:032x}" for n in (2, 3, 4)]
