"""Small changes outside the runner. Keep neither button commands nor page contents in the journal."""
from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager, nullcontext

from .actions.pc import ActionError
from .config import drop_settings, read_settings


def page(brain, *names):
    deeds = getattr(brain, "deeds", None)
    return deeds.page(*names) if deeds else nullcontext()


def _here(brain):
    if not brain.at_unlocked_computer():
        raise ActionError("Ask me yourself at the unlocked computer.")


# Never restore permission, account, listening, retention or startup choices from a deed.
# These only affect presentation. A change still goes through Settings' own validation.
PREFERENCES = frozenset("""
hud.city hud.units quiz.level debate.level presenting.level council.on_decisions
voice.speech_speed voice.kokoro_voice personality.humour mood.quiet_at_night
hud.colour hud.form hud.sounds hud.fullscreen hud.entrance hud.show_work hud.home
hud.music hud.now_playing hud.stars hud.orb hud.orb_corner hud.wallpaper hud.start_in
phone.car_voice voice.conversation_seconds voice.silence_seconds voice.barge_in_mode
headsup.event_minutes headsup.quiet_from headsup.quiet_until guide.tips morning_check.at
""".split())


def _values(settings, keys):
    stored = read_settings(settings.cfg.folder)
    return {k: [settings.value(settings.find(k)), settings._look(stored, k)] for k in keys}


@contextmanager
def preferences(settings, rows):
    deeds = getattr(settings.brain, "deeds", None)
    keys = [s.key for s in rows if s.key in PREFERENCES and not s.kept]
    if not deeds or deeds._undoing or not keys:
        yield
        return
    with deeds.page():
        try:
            before = _values(settings, keys)
        except (ValueError, OSError):
            before = {}
        yield
        if before:
            try:
                after = _values(settings, keys)
            except (ValueError, OSError):
                return
            changed = [k for k in keys if after[k] != before[k]]
            if changed:
                deeds.did("changed " + ", ".join(settings.find(k).title for k in changed),
                          {"do": "settings", "was": {k: before[k] for k in changed}, "now": {k: after[k] for k in changed}},
                          back="Your settings are back.", kept="hud.city" not in changed)


def settings_back(brain, how):
    _here(brain)
    s, was = brain.settings, how["was"]
    with s._lock:
        if not was.keys() == how["now"].keys() <= PREFERENCES or any(not s.find(k) for k in was):
            raise ActionError("Those settings aren't available here.")
        if _values(s, was) != how["now"]:
            raise ActionError("Your settings have changed since. I've left them alone.")
        for k, (v, _) in was.items():
            if s._checked(s.find(k), v) != v:
                raise ActionError("That choice isn't available now.")
        for k, (v, override) in was.items():
            if not s.change(k, v)["ok"]:
                raise ActionError("I couldn't save the previous setting.")
            if override is None:
                drop_settings([k], s.cfg.folder)


def _fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def buttons_changed(deeds, before, after):
    if not deeds or before == after:
        return
    # Addition and reordering only need ids. Don't duplicate a phrase, a removed
    # button or a label on disk, or revive a pairing, even with a yes.
    ids = [r["id"] for r in before]
    how = {"do": "phone_buttons", "ids": ids, "left": _fingerprint(after)}
    if any(r not in after for r in before):
        how["rows"] = before
    deeds.change("changed your phone buttons", how, kept="rows" not in how, back="Your buttons are back as they were.")


def buttons_back(brain, how):
    _here(brain)
    phone = brain.phone
    with phone._lock:
        buttons = phone.buttons
        if not buttons.enabled or not buttons._page(""):
            raise ActionError("Phone buttons need a connected phone or iPad.")
        if _fingerprint(buttons.items) != how["left"]:
            raise ActionError("Your buttons have changed since. I've left them alone.")
        rows = {r["id"]: r for r in how.get("rows", buttons.items)}
        buttons._save([rows[k] for k in how["ids"]])
    phone.stir()


def withdraw(brain, how):
    _here(brain)
    phone = brain.phone
    with phone._lock:
        for device in phone.phones:
            for item in device.get("files", ()):
                if _fingerprint(item["id"]) == how["offer"]:
                    old = device["files"]
                    device["files"] = [f for f in old if f is not item]
                    try:
                        phone._save()
                    except OSError:
                        device["files"] = old
                        raise ActionError("I couldn't withdraw the file.") from None
                    phone.stir()
                    return "It's off the phone page. Any copies already saved stay on the phone."
    raise ActionError("That offer is gone already.")


def offered(brain, item):
    if deeds := getattr(brain, "deeds", None):
        deeds.did("put a file on your phone page", {"do": "phone_file", "offer": _fingerprint(item["id"])})


def needs_back(brain, how):
    n = brain.needs
    with n._lock:
        key = next((k for k in n._gone if _fingerprint(k) == how["key"]), None)
        if not key or n._gone[key] != how["day"]:
            raise ActionError("That list has changed since.")
        del n._gone[key]
        n._save()
        n._last = (-1e9, [])


def dismissed(brain, key, day):
    if deeds := getattr(brain, "deeds", None):
        deeds.change("dismissed an item that needed you", {"do": "dismissed", "key": _fingerprint(key), "day": day},
                     back="I'll show it again if it still needs you.")


def gadget_back(brain, how):
    _here(brain)
    g = brain.gadgets
    with g._keeping:
        tool = g.tools.get(how["key"])
        if not tool or [tool["v"], tool.get("saved"), tool["kept"]] != how["now"]:
            raise ActionError("That tool has changed since. I've left it alone.")
        saved, tool["kept"] = how["was"]
        if saved is None:
            tool.pop("saved", None)
        else:
            tool["saved"] = saved
        g._keep()
    if g.stage:
        g._put_up(how["key"])


def palace_changed(palaces, key, removed):
    with palaces._keeping:
        entry = (palaces.gone if removed else palaces.palaces).get(key)
        if entry:
            palaces.deeds.did("removed a memory palace" if removed else "built a memory palace",
                              {"do": "palace", "key": key, "removed": removed, "left": _fingerprint(entry)},
                              alone=not removed, back="Your memory palace is back." if removed else "I've put that palace away.")


def palace_back(brain, how):
    _here(brain)
    p, key = brain.palaces, how["key"]
    with p._keeping:
        live, gone = p.palaces, p.gone
        source, target = (gone, live) if how["removed"] else (live, gone)
        if key in target or key not in source or _fingerprint(source[key]) != how["left"]:
            raise ActionError("That palace has changed since. I've left it alone.")
        if how["removed"]:
            live[key] = {**gone.pop(key), "gone": ""}
            p._keep()
        else:
            p.forget(key, for_good=False)


def explanation_item(queue, item):
    from .deed_files import marks

    state = {"id": item["id"], "left": _fingerprint(item)}
    if item.get("picture"):
        picture = queue.pictures / item["picture"]
        if picture.parent != queue.pictures or not (mark := marks([(picture, None)])):
            return None
        state["picture"] = mark
    return state


def explanation_back(brain, how):
    _here(brain)
    q = brain.explain_later
    with q._lock:
        item = next((v for v in q.items if v["id"] == how["item"]["id"]), None)
        if not item or explanation_item(q, item) != how["item"]:
            raise ActionError("The saved explanation has changed since. I've left it alone.")
        q.drop([item["id"]])


def caption_back(brain, how):
    _here(brain)
    editor = brain.video_captions
    with editor._lock:
        job = editor._draft()
        if not job or editor._active() or _fingerprint([job["asked"], job["cues"], job["style"]]) != how["left"]:
            raise ActionError("The captions have changed since. I've left them alone.")
        rows, style, start = how["was"]
        visible = editor._visible(brain.stage) is job
        job.update(cues=rows, style=style)
        editor._page(job, start)
    if visible:
        brain.stage.put_up(**editor.card)


def remember_cards(cards, deck, *, card=None, before=None):
    # Store only an identifier, a digest, and (for reviews) scheduling metadata.
    how = {"do": "flashcards", "id": deck["id"], "left": _fingerprint(deck)}
    if card is not None:
        how.update(index=next(i for i, c in enumerate(deck["cards"]) if c is card),
                   was={k: before[k] for k in ("step", "due")})
    cards.brain.deeds.did("updated a flashcard review" if card else "made a flashcard deck", how)


def cards_back(brain, how):
    _here(brain)
    cards = brain.flashcards
    deck = next((d for d in cards.decks if d["id"] == how["id"]), None)
    if not deck or _fingerprint(deck) != how["left"]:
        raise ActionError("Your flashcards have changed since. I've left them alone.")
    try:
        if "index" not in how:
            cards.forget([how["id"]])
            return "That deck is gone."
        card = deck["cards"][how["index"]]
        old = card.copy()
        card.update(how["was"])
        try:
            cards._save(cards.decks)
        except OSError:
            card.update(old)
            raise
    except OSError:
        raise ActionError("Your decks may have changed since. I couldn't save the change.") from None
    return "The review date is back."


def mock_back(brain, how):
    from . import study_store

    _here(brain)
    m = brain.mock_exam
    if _fingerprint(m.paper) != how["left"] or m._running():
        raise ActionError("The mock exam has changed since. I've left it alone.")
    try:
        if how["was"]:
            m._original = study_store.save(m.path, m._original, how["was"])
            m.paper, m.card = how["was"], None
        else:
            m.forget()
    except OSError:
        raise ActionError("The saved mock exam may have changed since.") from None


def saved_text_back(brain, how):
    _here(brain)
    texts = brain.reusable_texts
    with texts._lock:
        items = texts.shareable()
        if items is None or items.get(how["key"]) != how["now"]:
            raise ActionError("That saved text has changed since. I've left it alone.")
        try:
            texts.take_in({how["key"]: how["was"]})
        except (OSError, ValueError):
            raise ActionError("I couldn't put that saved text back.") from None


def awake_now(pc):
    a = getattr(pc, "_awake", None)
    return (a._until.isoformat() if a._until else "on") if a and a.holding() else "off"


def awake_back(brain, how):
    pc = brain.actions.pc
    if awake_now(pc) != how["now"]:
        raise ActionError("Keep awake has changed since.")
    return pc.keep_awake(how["was"])


HOW = {"settings": settings_back, "phone_buttons": buttons_back, "phone_file": withdraw, "dismissed": needs_back,
       "gadget_data": gadget_back, "awake": awake_back, "saved_text": saved_text_back, "palace": palace_back,
       "flashcards": cards_back, "mock_exam": mock_back, "captions": caption_back, "explanation": explanation_back}
