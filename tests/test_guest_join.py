"""The newer owner paths must not gain a visitor through a second dispatcher."""
from types import SimpleNamespace

import pytest

from jarvis import main
from jarvis.actions.pc import ActionError
from jarvis.actions.runner import Action, Plan, TOOLS
from jarvis.conversation import hidden, unkept
from jarvis.guest import START, GuestMode
from jarvis.guide import FEATURES
from jarvis.helpers import Helpers
from jarvis.thread_page import ThreadPage
from test_guest import home, room, visit
from test_other_computer import world
from test_screen_share import SECRET
from test_show import no


def test_all_registered_actions_and_guide_phrases_stop_before_owner_dispatch(visit):
    b = visit.brain
    b.actions.brain = b
    b._instant = b._answer = b.actions._go = b.actions._carry_out = no
    for feature in FEATURES:
        for phrase in feature.say:
            assert b.command(phrase) is b.local_route(phrase) is None, phrase
            assert b.route(phrase).reason == "guest mode", phrase
            assert b.instant(phrase).details == {"local": "guest"}, phrase
            assert b.answer(phrase).details == {"local": "guest"}, phrase
    for tool in TOOLS:
        step = Action(tool, SECRET)
        assert b.actions.run(Plan(actions=[step])) == "Guest mode is on.", tool
        with pytest.raises(ActionError, match="Guest mode"):
            b.actions._do(step)
    assert not b.at_unlocked_computer() and not b.history and not visit.prompts


@pytest.mark.parametrize("feature", [f for f in FEATURES], ids=lambda f: f.key)
def test_cards_do_not_reach_existing_or_new_views(visit, feature):
    h = visit.hud
    q = h.bus.subscribe()
    h.stage.put_up(SECRET, unkept(SECRET), kind=feature.key, key=feature.key, private=True)
    h.bus.publish("stage", card=h.stage.card)
    assert SECRET not in str((list(q.queue), h.info(), h.stage.snapshot(), h.lock.scene(), h.bar.scene()))
    assert not h.stage.work() and h.quick.blocked()
    h.bus.unsubscribe(q)


def test_guest_cannot_inspect_or_undo_even_a_previously_confirmed_group(home):
    b, journal = home.brain, home.brain.deeds
    b.actions.brain = b
    group = journal.did(SECRET, {"do": "settings", "was": SECRET})
    assert journal.receipt(group) and journal.reversible(group)
    journal.ask_undo(group)
    pending = b.actions.pending
    assert pending and b.guest.start() == START and not b.actions.pending
    assert not journal.receipt(group) and not journal.reversible(group) and not journal.about()
    for words in ("Undo that", "Undo the last three", "What did you do today?", "Redo that", "What went wrong?", "yes"):
        main.respond(b, home.speaker, words, home.hud.bus, source="typed")
    assert not journal.handle("What did you do today?")
    assert all(answer == "Guest mode is on." for answer in
               (journal.tell(), journal.undo_last(), journal.undo_named(SECRET), journal.undo_several("3", None), pending.run()))
    assert SECRET not in str((home.voice.lines, home.prompts, home.hud.info(), b.history))
    assert not journal.items[0].undone and not b.actions.pending
    assert b.guest.by_phone(b.guest.visit)["ok"] and SECRET in journal.receipt(group)


def test_private_turn_and_failure_memory_are_separate_from_the_visit(home):
    b, h = home.brain, home.hud
    b.record.bind(h.bus)
    b.went_wrong.remember(("login", "", "Claude"))
    b.record.reply("Off the record")
    assert b.record.on and b.guest.start() == START
    assert not h.info()["off_record"] and not h.lock.scene()["off_record"]
    b.record.reply = no
    b.went_wrong.remember(("timeout", "", "ChatGPT"))
    assert "Claude" not in b.went_wrong.explain("What went wrong?")
    assert b.went_wrong.last == ("login", "", "Claude")
    for text in ("Back on the record", "Why didn't that work?", "Forget what I just said"):
        assert main.respond(b, home.speaker, text, h.bus)["local"] == "guest"
    assert b.record.on and "Claude" not in str(home.prompts)
    assert b.guest.by_phone(b.guest.visit)["ok"] and h.info()["off_record"]


@pytest.mark.parametrize("option", ["private", "timer", "alarm", "reminder", "buzz", "here", "aside", "check", "final"])
def test_no_private_banners_labels_questions_or_history(visit, option, monkeypatch):
    b, bus = visit.brain, visit.hud.bus
    monkeypatch.setattr(main, "ALARM_TIMES", 1)
    b.log.write = no
    events = bus.subscribe()
    curtain = events.get_nowait()
    assert curtain["event"] == "stage" and curtain["show"]["guest"] and SECRET not in str(curtain)
    notify = main.announcer(b, visit.speaker, bus)
    notify(SECRET, private=True, **({option: no if option in ("check", "final") else True} if option != "private" else {}))
    assert not visit.voice.lines and not b.history and not b.actions.pending
    assert SECRET not in str((visit.share._news, b.guest.waiting, list(events.queue), bus.log))
    assert [x["event"] for x in list(events.queue)] == (["alert"] if option in ("alarm", "timer") else [])


@pytest.mark.parametrize("source", ["quick", "typed", "voice", "phone", "computer", "offline", "schedule"])
def test_input_pending_across_a_whole_visit_cannot_accept_a_later_question(home, source):
    import time
    b = home.brain
    before = time.monotonic()
    assert b.guest.start() == START and b.guest.by_phone(b.guest.visit)["ok"]
    b.actions._ask("Send to Mira?", no, sending=True)
    assert main.respond(b, home.speaker, "yes", home.hud.bus, source=source, received=before) == {}
    assert b.actions.awaiting() and not home.prompts


def test_two_waiting_questions_do_not_replace_a_pending_undo(home):
    b = home.brain
    journal = b.deeds
    group = journal.did("changed a setting", {"do": "settings"})
    journal.ask_undo(group)
    first = b.actions.pending
    assert first
    notify = main.announcer(b, home.speaker, home.hud.bus)
    assert not notify("A job needs your yes.", final=no)
    assert b.actions.pending is first and not home.voice.lines
    assert b.guest.start() == START
    b.actions.brain = b
    b.actions._ask("Second question?", no, sending=True)
    assert b.actions.answer_pending("yes") == "Guest mode is on."
    assert b.actions.agree(b.actions.pending) == "Guest mode is on."
    assert b.guest.by_phone(b.guest.visit)["ok"] and not b.actions.pending
    assert not journal.items[0].undone


@pytest.mark.parametrize("kind", ["skills", "plugins", "errands", "research", "maker", "workshop", "gadgets", "palaces",
                                  "replays", "reels", "legion", "vault_maker", "video_captions", "recording_notes"])
def test_chatgpt_and_thread_results_wait_before_cards_or_questions(visit, kind):
    job = SimpleNamespace(jobs=[{"state": "asking", "title": SECRET}], watch=lambda: None)
    b = SimpleNamespace(guest=visit.brain.guest, actions=visit.brain.actions, **{kind: job})
    main._tell_jobs(b, visit.hud.bus, no)
    assert job.hold()
    assert not job.announce(SECRET, {"key": kind, "text": SECRET}, final=no)
    if kind == "errands":
        job.brain = b
        helpers = Helpers(b)
        assert not helpers.company() and not helpers.snapshot()
        assert not helpers.answer("x", "q", "yes") and not helpers.open("x", 0)
        assert not helpers.stop("a" * 32, True, from_page=True)
        page = ThreadPage(job)
        for do in ("show", "open", "say", "pause", "resume", "stop"):
            assert not page.from_page(dict(do=do, id="x", text="yes"))["ok"]


def test_visit_cannot_begin_over_an_open_teleprompter(home):
    b = home.brain
    b.live_show.prompter.speech = SECRET
    assert "teleprompter" in b.guest.start() and not b.guest.on


def test_unkept_words_cannot_operate_guest_controls(home):
    g = home.brain.guest
    assert not g.starts(unkept("Start guest mode"))
    assert g.start() == START
    home.brain.actions.pc.media = no
    assert not g.answer(unkept("play")) and not home.prompts
    assert SECRET not in hidden(g.answer(SECRET)) and not home.brain.history


def test_a_linked_move_stops_before_the_next_tab(world):
    from test_move_to_other import pair, say, tab
    pc, mac = pair(world, [tab(i, path=f"week/{i}", front=i == 3) for i in range(1, 4)])
    mac.other.visiting = lambda: bool(mac.pages)
    assert "Shall I" in say(pc, "move my work to my Mac")
    say(pc, "yes")
    assert len(mac.pages) == 1


def test_phone_buttons_cards_and_daily_wall_stay_private(home, tmp_path):
    import test_phone as phone
    from test_phone_buttons import button
    b = home.brain
    p = b.phone = phone.line(tmp_path, answer=no)
    p.stage = phone.Card()
    try:
        auth = phone.connected(p)
        row = button(p, auth, "Open my notes", SECRET)
        mark = p.phones[0]["key"]
        assert SECRET in str(p.buttons.state(mark))
        b.guest = GuestMode(b)
        assert b.guest.start() == START
        assert not p.buttons.state(mark)
        assert p.buttons.press(mark, row["id"], row["text"])
        assert p.buttons.edit(mark, dict(do="rename", label="Visit"))[0] == 403
        p.needs = SimpleNamespace(today=no)
        assert not p._to_show(dict(title=SECRET, text=SECRET), fresh=True)
        assert SECRET not in str((p.wall(), p.picture(mark=mark)))
        assert not list(p.turn(row["text"], None, False, page=True, button=row["id"], mark=mark))
    finally:
        p.close()


def test_phone_covers_an_open_page_and_discards_an_old_reply():
    from test_phone_patience import PAGE, node

    look = PAGE[PAGE.index("function coverGuest("):PAGE.index("setInterval(", PAGE.index("async function look()"))]
    send = PAGE[PAGE.index("async function sendText("):PAGE.index("let sending = false;")]
    assert node(look + send + """
const document = {body:{dataset:{}}}, end = {dataset:{}}, $ = id => id === "guest-end" ? end : {open:true};
const kept = {key:"paired"}, now = {asked:1, seen:2, state:"ready", two:[]}, LOOKING = 5000;
const seen = [], close = () => seen.push("closed"), episode = {close}, remote = {close}, scan = {close},
      vision = {close}, lesson = {close}, dropSigning = close, player = {stop:close}, ears = {stop:close};
const said = {replaceChildren:close}, shownLines = {clear:close}, location = {reload:()=>seen.push("reload")};
const setRecord = () => seen.push("private"), show = () => seen.push("lost"), seeing = () => true;
const call = () => new Promise(resolve => replies.push(s=>resolve({ok:true, json:async()=>s}))), replies = [];
(async () => {
  const old = look(), latest = look();
  replies[1]({guest:"visit-1"}); await latest;
  replies[0]({said:["private"]}); await old;
  const typed = await sendText("yes");
  const changed = look(); replies[2]({guest:"visit-2"}); await changed;
  const back = look(); replies[3]({said:[]}); await back;
  console.log(JSON.stringify([seen, typed, document.body.dataset.guest, now.seen, now.asked, end.dataset.visit]));
})();
""") == [["closed"] * 10 + ["reload"], False, "on", 0, 2, "visit-2"]
