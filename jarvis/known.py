"""One page of everything Jarvis keeps about the user, what leaves the computer and who gets it, with a way to delete any of it:
"show me what you know about me", "what data do you keep about me?", "what leaves my computer?".

KINDS is the one list of what is kept and LEAVES the one list of where anything goes. tests/test_known.py keeps both honest: it fails when
a file in the workspace, or an address on the internet, is named anywhere in the code and in neither (nor in PLAIN or OTHER_HOSTS, with why).

- Deleting goes through whatever holds the thing, never behind its back to the file, or it would be written again a minute later. Each
  kind is read again afterwards, and only what is really gone is said to be.
- What two computers share (shared.py) is deleted on both. It is noted at once, so that closing him straight after can't bring it back.
- Nothing here calls a model, and nothing on the page is written to the debug log.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .request_words import after_preface
from . import file_io, programs, scan, u2net, unreadable
from .personality import normalize
from .unsubscribe_history import history as newsletter_history

MOST = 400        # rows of one kind sent to the page at a time
LONG = 280        # characters of one row
GROUPS = (("you", "About you"), ("did", "What you do and say"), ("asked", "What you asked me to keep"), ("found", "What I looked up or made"), ("in", "Sign-ins and your phone"))


class CannotDelete(Exception):
    """Why, as it is shown."""


def _id(*words) -> str:
    return hashlib.sha1("|".join(map(str, words)).encode()).hexdigest()[:16]


def _row(id: str, text, when: str = "") -> dict:
    text = " ".join(str(text).split())
    return {"id": id, "text": text if len(text) <= LONG else text[:LONG - 1].rstrip() + "…", "when": when}


def _day(stamp) -> str:
    """ISO text or seconds, as "24 Dec"."""
    try:
        at = datetime.fromisoformat(str(stamp)) if isinstance(stamp, str) else datetime.fromtimestamp(float(stamp))
    except (ValueError, TypeError, OSError, OverflowError):
        return ""
    return f"{at.day} {at:%b}" + (f" {at.year}" if at.year != date.today().year else "")


def _time(stamp) -> str:
    day = _day(stamp)
    return f"{day}, {datetime.fromisoformat(stamp):%H:%M}" if day else ""


def _at(b, path: str):
    """b.actions.gather and the like, or None where a step of it isn't there."""
    for name in path.split("."):
        b = getattr(b, name, None)
    return b


@dataclass(frozen=True)
class Kind:
    """Something he keeps. rows(it) lists it and drop(it, ids) deletes some. What has no rows can only be deleted whole, by wipe(it)."""
    key: str
    group: str
    title: str
    what: str                      # what it is and where it came from
    it: str                        # what holds it, as a part of Brain. "" is Brain itself
    files: tuple[str, ...] = ()    # in the workspace, unless `at` says otherwise
    rows: object = None
    drop: object = None
    wipe: object = None            # all of it. None: every row is dropped
    count: object = None           # how many, where listing them all takes a while
    at: object = None              # at(b): its files, where they aren't in the workspace
    part: str = ""                 # its name in shared.py, if both computers have it
    unit: str = "item"
    note: str = ""                 # what deleting it means, if that isn't plain
    ask: str = ""                  # instead of "Delete?"
    every: bool = True             # part of "Delete everything"


# ---------- about you ----------
def _forgotten(b, texts: list[str]):
    """What was said about these goes as well: from the conversation, remembered answers and the debug log."""
    from .memory import Memory

    concerns = Memory._concerning(texts)
    if b.memory:
        m = b.memory
        with m._lock:
            m.waiting = [w for w in m.waiting if not concerns(w["text"])]
            m._undo, m._said, m._rest = None, None, []  # gone for good: "put that back" has nothing left to put back
            m._save()
    b._forget(concerns)


def _drop_facts(b, ids):
    m = b.memory
    with m._lock:
        gone = [(k, v["text"]) for k, v in m.shareable().items() if k in ids and "text" in v]
        m.facts = [f for f in m.facts if f.text not in {t for _, t in gone}]
        m._save()
    _forgotten(b, [t for _, t in gone])


def _wipe_facts(b):
    waiting = [w["text"] for w in b.memory.waiting]
    _drop_facts(b, set(b.memory.shareable()))
    b.memory.learn_none_of_it()
    if waiting:
        _forgotten(b, waiting)


def _fact_rows(b):
    m = b.memory
    m._expire()
    kept = sorted(((k, v) for k, v in m.shareable().items() if "text" in v), key=lambda kv: -kv[1]["at"])
    return [_row(k, v["text"], _day(v["at"])) for k, v in kept] + [_row(f"w{w['id']}", w["text"], "Not looked at yet") for w in reversed(m.waiting)]


def _drop_facts_or_waiting(b, ids):
    m = b.memory
    with m._lock:
        waiting = [w["text"] for w in m.waiting if f"w{w['id']}" in ids]
        m.waiting = [w for w in m.waiting if f"w{w['id']}" not in ids]
        m._save()
    _drop_facts(b, ids)
    if waiting:
        _forgotten(b, waiting)


def _taste_rows(t):
    return [_row(x.id, f"{x.shown}" + (f" (seen {x.seen} times)" if x.seen > 1 else ""), _day(x.at)) for x in reversed(t.items)] + \
           [_row(w["id"], f"What you changed in {'an' if w['kind'] == 'email' else 'a'} {w['kind']}" + (f" to {w['who']}" if w["who"] else "") + (f": “{w['said']}”" if w["said"] else ", by hand"), "Not looked at yet") for w in reversed(t.waiting)] + \
           [_row(_id("file", f["path"]), f"The words of {Path(f['path']).name}, to see what you change", _day(f["at"])) for f in reversed(t.files)]


def _drop_taste(t, ids):
    with t._lock:
        t.files = [f for f in t.files if _id("file", f["path"]) not in ids]
        t.remove(ids)


def _note_part(b):
    from .shared import NoteLines

    return NoteLines(b.notes)


def _note_rows(b):
    there = _note_part(b).read()
    if there is None:
        raise OSError("notes.md can't be read")
    return [_row(k, v["line"].lstrip("-* "), v["under"]) for k, v in there.items()]


def _drop_notes(b, ids):
    part = _note_part(b)
    gone = {k: v for k, v in (part.read() or {}).items() if k in ids}
    if gone:
        part.write(dict.fromkeys(gone))
        _forgotten(b, [v["line"].lstrip("-* ") for v in gone.values()])


def _people_lines(contacts):
    from .shared import NoteLines

    try:
        raw = unreadable.plain(contacts.path)
    except FileNotFoundError:
        return "", []
    return raw, [(i, line) for i, _, line in NoteLines.lines(raw) if re.match(r"[-*]\s+[^:]+:", line)]


def _drop_people(contacts, ids):
    raw, lines = _people_lines(contacts)
    gone = {i for i, line in lines if _id(line) in ids}
    file_io.write(contacts.path, "\n".join(x for i, x in enumerate(raw.splitlines()) if i not in gone) + "\n", replace=True)


def _drop_heard(b, ids):
    if "mac_contacts" in ids:
        b.mac_contacts.forget()
    if b.heard_names:
        b.heard_names.learned = {k: v for k, v in b.heard_names.learned.items() if _id("name", k) not in ids}
        b.heard_names._save()
    pc = _at(b, "actions.pc")
    if getattr(pc, "_heard_as", None):
        pc._heard_as = {k: v for k, v in pc._heard_as.items() if _id("app", k) not in ids}
        if pc.heard_file and pc.heard_file.exists():
            pc.heard_file.write_text(json.dumps(pc._heard_as, indent=1), encoding="utf-8")


def _heard_rows(b):
    learned = b.heard_names.learned if b.heard_names else {}
    hints = getattr(b, "mac_contacts", None)
    mac = [_row("mac_contacts", "Names from Mac Contacts (until I close)")] if hints and hints.hints() else []
    return mac + [_row(_id("name", k), f"“{k}” is {v}") for k, v in learned.items()] + \
           [_row(_id("app", k), f"“{k}” is {programs.called(v) or 'a program of yours' if v.startswith(programs.PROGRAM) else v}") for k, v in (getattr(_at(b, "actions.pc"), "_heard_as", None) or {}).items()]


def _wipe_voice(v):
    with v._lock:
        v.prints, v.likes, v.also, v.first, v.news = [], [], [], [], ""
        v._save()


def _drop_places(leaving, ids):
    gone = {name for name in leaving.places if _id(name) in ids}
    leaving.take_in(dict.fromkeys(gone))
    with leaving._lock:
        leaving.plans = {k: p for k, p in leaving.plans.items() if p["place"] not in gone}
        leaving.found = {}  # drives already looked up, some of them from there
        leaving._save()


# ---------- what you do and say ----------
def _talk_rows(b):
    """What was said, newest first, as far back as fits on the page."""
    from .convlog import _worded

    rows, files = [], b.log._files()
    for _, _, path in reversed(files):
        for line in reversed(path.read_text(encoding="utf-8", errors="replace").splitlines()):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or not _worded(e):
                continue
            said, answer = (" ".join(str(e.get(k) or "").split()) for k in ("text", "reply"))
            text = " → ".join(x for x in (said[:130], answer[:130]) if x) or str(e.get("misheard") or e.get("said") or "")
            rows.append(_row(_id(e.get("ts"), e.get("session"), e.get("event")), text, _time(str(e.get("ts", "")))))
            if len(rows) >= MOST:
                return rows
    return rows


def _drop_talk(b, ids):
    b.log.scrub(lambda e: _id(e.get("ts"), e.get("session"), e.get("event")) in ids)
    _drop_talking(b)


def forget_file_choices(b):
    """Drop short-lived follow-ups without touching the documents or saved cards."""
    if b.files:
        b.files.revisit()
    b.same_letter.forget()
    b.compare_folders.forget()
    if collages := _at(b, "file_jobs.edits.collages"):
        collages.last = None
    if words := getattr(b, "word_list", None):
        words.latest = words.card = None
    if b.stage:
        b.stage.forget_card("timeline")


def _drop_talking(b):
    """The conversation as he has it in mind. It holds the same words, without the times, so all of it goes."""
    b.history.drop(lambda text: True)
    b.compare_documents.forget()
    forget_file_choices(b)
    if review := getattr(b, "went_wrong", None):
        review.last = None
    if b.what_heard:
        b.what_heard.forget_turn()
        if b.stage:
            b.stage.forget_card("what_heard")
    if b.ways:
        b.ways.forget()
    if b.cache:
        b.cache.clear()
    if b.memory:
        b.memory.learn_none_of_it()
    if b.phone:
        b.phone.said = []
    if getattr(b, "lab_results", None):
        b.lab_results.forget()
    if b.known.show:
        b.known.show("forget", "")


def _wipe_talk(b):
    if b.log.enabled:
        with b.log._lock:
            for _, _, path in b.log._files():
                path.unlink(missing_ok=True)
    _drop_talking(b)


def _hours(seconds: float) -> str:
    minutes = round(seconds / 60)
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def _time_rows(d):
    rows = []
    for day, each in sorted(d.days.items(), reverse=True):
        top = sorted(each.items(), key=lambda kv: -kv[1])
        rows.append(_row(day, f"{_hours(sum(each.values()))}: " + ", ".join(f"{k.partition(':')[2] or k} {_hours(s)}" for k, s in top[:6]) + (" and more" if len(top) > 6 else ""), _day(day)))
    return rows


def _drop_days(d, ids):
    with d._lock:
        d.days = {day: each for day, each in d.days.items() if day not in ids}
        d._film = d.card = None
    d.save()


def _week_rows(week):
    kept = week.diary.kept
    return [_row(_id("game", g["start"]), f"Played {g['game']}, {_hours(g['seconds'])}", _day(g["start"])) for g in reversed(kept["games"])] + \
           [_row(_id("work", h["at"], h["title"]), f"Handed in {h['title']}", _day(h["at"])) for h in reversed(kept["handed"])]


def _drop_week(week, ids):
    d = week.diary
    with d._lock:
        d.kept["games"] = [g for g in d.kept["games"] if _id("game", g["start"]) not in ids]
        d.kept["handed"] = [h for h in d.kept["handed"] if _id("work", h["at"], h["title"]) not in ids]
        d.save()


def _drop_habits(h, ids):
    with h._lock:
        for key in [k for k in h.things if _id(k) in ids]:
            for kept in (h.things, h._seen):
                kept.pop(key, None)
        h._ripe = h._open = h._front = None
        h._save()


def _open_rows(w):
    return [_row(_id(s["start"]), ", ".join(dict.fromkeys(str(t.get("name", "")) for t in s["things"])) or "Nothing by name", _time(datetime.fromtimestamp(s["start"]).isoformat()))
            for s in reversed(w.sessions)]


def _drop_open(w, ids):
    with w._lock:
        gone = [s for s in w.sessions if _id(s["start"]) in ids]
        w.sessions, w._told = [s for s in w.sessions if _id(s["start"]) not in ids], ()
        w._write()
    for s in gone if w.history else ():
        w.history.drop_time(s["start"], s["end"])


def _had_open_rows(h):
    with h._lock:
        things = sorted(h.things.values(), key=lambda e: -e["seen"][-1][1])
        return [_row(_id(e["kind"], e["key"]), f"{e['title'] or e['name']}{' (' + e['site'] + ')' if e['site'] else ''}", _time(datetime.fromtimestamp(e["seen"][-1][1]).isoformat())) for e in things]


def _drop_rewind(r, ids):
    gone = {s for s, _, _ in r.rows() if _id("screen", s) in ids}
    r.forget(lambda f: f.stretch in gone)


def _diary_rows(d):
    return [_row(day.isoformat(), d._told(his, own), _day(day.isoformat())) for day, his, own in reversed(d.days())]


def _drop_diary(d, ids):
    d.remove([k for k in list(d.kept) if k.partition("|")[0] in ids])


def _drop_study(f, ids):
    with f._lock:
        f.log = [e for e in f.log if _id(e["start"]) not in ids]
        f._save()


def _drop_deeds(d, ids):
    from .downloads_log import forget_undo, journal

    with d._lock:
        tidy = [i.tag for i in d.items if _id(i.at, i.did) in ids and (i.how or {}).get("do", i.expired_kind) == "downloads"]
        if tidy:
            forget_undo(journal(d), tidy)
        tickets = [i.tag for i in d.items if _id(i.at, i.did) in ids and (i.how or {}).get("do", i.expired_kind) == "versions"]
        if tickets:
            d.brain.versions.store.forget_undo(tickets)
        shots = [i.tag for i in d.items if _id(i.at, i.did) in ids and (i.how or {}).get("do", i.expired_kind) == "screenshots"]
        if shots:
            d.brain.screenshots.store.forget_undo(shots)
        for i in d.items:
            if _id(i.at, i.did) in ids and (i.how or {}).get("do") == "spreadsheet" and d.brain.spreadsheet:
                d.brain.spreadsheet.excel.copies.pop(i.how["id"], None)
        photos = [i.tag for i in d.items if _id(i.at, i.did) in ids and (i.how or {}).get("do", i.expired_kind) == "double_photos"]
        if photos:
            d.brain.double_photos.forget_undo(photos)
        copies = [i.tag for i in d.items if _id(i.at, i.did) in ids and (i.how or {}).get("do", i.expired_kind) == "double_files"]
        if copies:
            d.brain.double_files.forget_undo(copies)
        d.items = [i for i in d.items if _id(i.at, i.did) not in ids]
        d._last_undone = None
        d._save()


def _wipe_deeds(d):
    from .downloads_log import journal

    _drop_deeds(d, {_id(i.at, i.did) for i in d.items})
    if d.path:
        journal(d).unlink(missing_ok=True)  # which files were moved in Downloads, for taking it back


def _drop_dictations(p, ids):
    with p._lock:
        p.items = [i for i in p.items if _id(i["at"]) not in ids]
        p._save()


def _drop_copied(c, ids):
    with c._lock:
        c.items = [i for i in c.items if _id(id(i)) not in ids]


# ---------- what you asked me to keep ----------
def _wipe_shown(s):
    s.items = []
    s._save()
    s.learned()


def _drop_shown(s, ids):
    s.items = [t for t in s.items if t.id not in ids]
    s._save()
    s.learned()


def _routine_rows(p):
    with p._lock:
        p._load()
        return [_row(_id(x.name), x.name + (f": “{x.triggers[0]}”" if x.triggers else "") + (f" ({'; '.join(w.rstrip('.') for w in [*x.told, *x.preferences])})" if x.told or x.preferences else ""), _day(x.last_used) if x.last_used else "") for x in p.active()] + \
               [_row(_id("seen", k), f"Seen, not learned yet: “{v[-1]['request']}”") for k, v in p.watching.items() if v]


def _drop_routines(p, ids):
    with p._lock:
        p.items = [x for x in p.items if _id(x.name) not in ids]
        p.watching = {k: v for k, v in p.watching.items() if _id("seen", k) not in ids}
        p.last = p._email = None
        p._save()


def _wipe_routines(p):
    with p._lock:
        p.items, p.watching, p.last, p._email = [], {}, None, None
        p._save()


def _drop_layouts(w, ids):
    w.layouts = {k: v for k, v in w.layouts.items() if _id(k) not in ids}
    w._write()


def _watch_rows(b):
    mail, chats, pages = _at(b, "actions.mail_alerts"), _at(b, "actions.messages.chats.alerts"), b.pages
    football = [_row("match", "Football match, goal calls and spoilers")] if getattr(b, "match", None) and b.match.kept() else []
    return football + [_row(_id("mail", p["name"]), f"Emails from {p['name']}", _day(p["since"].isoformat())) for p in (mail.people if mail else [])] + \
           [_row(_id("chat", p["name"]), f"WhatsApp messages from {p['name']}") for p in (chats.people if chats else [])] + \
           [_row(_id("page", w["id"]), f"{w.get('what') or w.get('title') or 'A web page'} ({w['url']})") for w in (pages.items if pages else [])] + \
           [_row(_id("window", w["id"]), f"{w['called']}: {w['words']}", _day(w["asked"])) for w in (b.on_watch.items if b.on_watch else [])]


def _drop_watches(b, ids):
    if "match" in ids and getattr(b, "match", None):
        b.match.forget()
    if b.on_watch:
        b.on_watch.forget(lambda w: _id("window", w["id"]) in ids)
    mail, chats, pages = _at(b, "actions.mail_alerts"), _at(b, "actions.messages.chats.alerts"), b.pages
    for it, kind in ((mail, "mail"), (chats, "chat")):
        if it and any(_id(kind, p["name"]) in ids for p in it.people):
            with it._lock:
                it.people = [p for p in it.people if _id(kind, p["name"]) not in ids]
                it._save()
            it._wake.set()
    if pages and any(_id("page", w["id"]) in ids for w in pages.items):
        with pages._lock:
            gone = {w["id"] for w in pages.items if _id("page", w["id"]) in ids}
            pages.items, pages._last = [w for w in pages.items if w["id"] not in gone], None
            pages.news = [n for n in pages.news if n.get("about") not in gone]
            pages._save()
        pages._wake.set()


def _drop_topics(p, ids):
    with p._lock:
        p.kept["topics"] = [t for t in p.kept["topics"] if _id(t) not in ids]
        p._save()


def _drop_trips(t, ids):
    with t._lock:
        gone = [x for x in t.trips if x["id"] in ids]
        t.trips, t._last, t._forecasts = [x for x in t.trips if x["id"] not in ids], ("", 0.0), {}
        t._save()
    if gone and t.reminders:
        said = {x["id"] for x in gone}
        t.reminders.take_in([], lambda r: r.kind == "trip" and r.what in said)


def _drop_gatherings(g, ids):
    with g._lock:
        g.items = [x for x in g.items if _id(x.what, x.asked_at, x.words) not in ids]
        g._save()


def _drop_answers(a, ids):
    with a._lock:
        a.items = [q for q in a.items if q.key not in ids]
        a._save()


def _drop_playlists(m, ids):
    for p in [p for p in m.made if _id(p.uri) in ids]:
        m.made.remove(p)
    if m.path:
        m.path.write_text(json.dumps([vars(p) for p in m.made], ensure_ascii=False), encoding="utf-8")


def _drop_one_jobs(jobs, ids):
    for i in [i for i in jobs.items if i.id in ids]:
        jobs._cancel(i)
        jobs._gone.pop(i.id, None)


def _reaction_rows(r):
    return [_row(x.id, f"{'Whenever' if x.each else 'When'} {r._when(x)}: {r._what(x)}", _day(x.made)) for x in r.rules]


def _drop_later(later, ids):
    said = later._cancel([i for i in later.items if i.id in ids])
    if any(i.id in ids for i in later.items):
        raise CannotDelete(said)


# ---------- what I looked up or made ----------
def _order_rows(o):
    return [_row(_id("parcel", p["id"]), f"{p['item'] or 'A parcel'} from {p['shop']}, {p['status']}", _day(p["at"])) for p in o.parcels] + \
           [_row(_id("sub", s["id"]), f"{s['name']} subscription", _day(s["at"])) for s in o.subs]


def _drop_orders(o, ids):
    with o._lock:
        for p in [*(p for p in o.parcels if _id("parcel", p["id"]) in ids), *(s for s in o.subs if _id("sub", s["id"]) in ids)]:
            o.closed[p["id"]] = "forgotten"  # or the next look at the mailbox brings it back
        o.parcels = [p for p in o.parcels if _id("parcel", p["id"]) not in ids]
        o.subs = [s for s in o.subs if _id("sub", s["id"]) not in ids]
        o.card = None
        o._save()


def _wipe_orders(o):
    with o._lock:
        o.parcels, o.subs, o.closed, o.fakes, o.said, o.looked, o.card = [], [], {}, [], {}, None, None
        o._save()


def _wipe_ias(b):
    ias = b.ias
    ias.kept = {k: {} for k in ias.kept}
    ias._save()


def _wipe_quiz(q):
    q.record.topics, q.record.recent, q.record._before = {}, {}, {}
    q.record._save()


def _toddles(b):
    near = _at(b, "actions.toddle")
    return [t for t in (near, getattr(near, "far", None)) if t]


def _wipe_school(b):
    for t in _toddles(b):
        t._data = None
        t.file.unlink(missing_ok=True)
    if getattr(b, "marks", None):
        b.marks.forget()


JOBS = (("research", "Looked into", "topic"), ("legion", "Sent the legion for", "topic"), ("reviser", "Worked on", "name"), ("lessons", "Lesson notes:", "subject"), ("recording_notes", "Recording notes for", "source"), ("video_captions", "Video captions for", "source"), ("skills", "Ran a skill:", "request"), ("errands", "Did a job:", "title"),
        ("plugins", "Used a plugin:", "request"), ("vault_maker", "Made a vault:", "subject"), ("maker", "Made a file:", "heard"), ("workshop", "Designed in 3D:", "name"), ("replays", "Went through your", "title"), ("gadgets", "Built a little tool:", "name"), ("podcasts", "Made an episode:", "topic"), ("palaces", "Built a memory palace:", "topic"), ("reels", "Made a reel:", "title"), ("deals", "Looked for a better price on", "topic"), ("new_pc", "Setting up a computer:", "title"), ("scam_check", "Looked up what others say of", "topic"))


def _job_rows(b):
    rows = []
    for name, did, about in JOBS:
        for j in getattr(_at(b, name), "jobs", []):
            going = j["state"] not in ("done", "failed")
            label = "Call notes" if name == "lessons" and j.get("call") else f"{did} {j.get(about) or 'something'}"
            rows.append((j["asked"], _row(_id(name, j["asked"], j.get(about)), label + (" (still going)" if going else ""), _day(j["asked"]))))
    return [r for _, r in sorted(rows, key=lambda x: x[0], reverse=True)]


def _drop_jobs(b, ids):
    going = False
    for name, _, about in JOBS:
        it = _at(b, name)
        if not getattr(it, "jobs", None):
            continue
        with it._lock:
            for j in [j for j in it.jobs if _id(name, j["asked"], j.get(about)) in ids]:
                if j["state"] not in ("done", "failed"):
                    going = True
                    continue
                it.jobs.remove(j)
                if name == "lessons":
                    it._delete_words(j)
                elif name in ("replays", "podcasts"):
                    it.forgot(j)
            it._save()
    if going:
        raise CannotDelete("One of these is still going. Stop it first, or wait until it's done.")


def _wipe_index(vault):
    path = vault.library.path
    for f in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        f.unlink(missing_ok=True)


def _wipe_computer(b):
    storage, pc = _at(b, "actions.health.storage") or _at(b, "health.storage"), _at(b, "actions.pc")
    if storage:
        with storage._lock:
            storage.drives = {}
    if getattr(pc, "cache_file", None):
        pc._apps = None
    for name in COMPUTER:
        (_workspace(b) / name).unlink(missing_ok=True)


COMPUTER = (".jarvis_storage.json", ".jarvis_apps.json", ".jarvis_playlists.json")


def _wipe_projects(b):
    r = b.room
    with r._lock:
        r.shots, r.previews = {}, []
        for f in r.folder.glob("*.html") if r.folder.is_dir() else ():
            f.unlink(missing_ok=True)
    r._save()


def _copies(b) -> list[Path]:
    """Older copies of the same things: from before the two computers were linked, and files that were put aside as he couldn't read them."""
    w = _workspace(b)
    return sorted([*w.glob("before-linking-*"), *w.glob(".jarvis_*.bad"), *w.glob(".jarvis_*.unreadable")]) if w.is_dir() else []


def _drop_copies(b, ids):
    for p in _copies(b):
        if _id(p.name) in ids:
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink(missing_ok=True)


# ---------- ways in ----------
def _wipe_chrome(chrome):
    chrome.close()
    if not chrome._lock.acquire(timeout=10):
        raise CannotDelete("My own Chrome is busy just now. Try again in a minute.")
    try:
        chrome._drop()
        if chrome.folder.is_dir():
            shutil.rmtree(chrome.folder)
    except OSError:
        raise CannotDelete("Some of it is still in use. Close the Chrome window I opened, then try again.") from None
    finally:
        chrome._lock.release()


def _taught_rows(m):
    return [_row(_id("skill", k), f"{k.replace('-', ' ').capitalize()}, a skill") for k in m.taught] + \
           [_row(_id("phrase", p), f"“{p}” means {' and then '.join(s.replace('-', ' ') for s in skills)}") for p, skills in m.phrases.items()]


def _drop_taught(m, ids):
    for folder in [k for k in m.taught if _id("skill", k) in ids]:
        if m._now(folder) in (None, m.taught[folder]):
            m.put(folder, None)
        else:  # the user has changed it since: that file is theirs, so I only forget that I wrote it
            del m.taught[folder]
            m._save()
    for phrase in [p for p in m.phrases if _id("phrase", p) in ids]:
        m.set_phrase(phrase, None)


def _drop_needle(n, ids=None):
    if n.file:
        n.file.unlink(missing_ok=True)
    n.playlist = ""


def _profiles(b) -> list[dict]:
    path = _workspace(b) / ".jarvis_profiles.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def _drop_profiles(b, ids):
    gone = [p for p in _profiles(b) if _id(p["name"], p["account"]) in ids]
    left = [p for p in _profiles(b) if p not in gone]
    (_workspace(b) / ".jarvis_profiles.json").write_text(json.dumps(left, indent=1), encoding="utf-8")
    those = _at(b, "actions.profiles")
    if those:  # one with sites is from config.yaml, which is the user's to change
        those.all = [p for p in those.all if p.sites or not any((p.name, p.account) == (g["name"], g["account"]) for g in gone)]


def _practised_rows(p):
    from .between import VOICES
    from .partner import STEPS

    return [_row(_id("practised", code), f"{VOICES[code]}: about {STEPS[k['step'] - 1][0]}, {k['turns']} answers, {len(k['slips'])} things to work on, {len(k['words'])} words", _day(k["at"]))
            for code, k in p.kept.items()]


def _phone_rows(phone):
    return [_row(_id(p["key"]), (p.get("name") or "A phone") + (", Send to Jarvis" if p.get("share") else ", in the car" if p.get("car") else ", on the watch" if p.get("watch") else ", places" if p.get("place") else ", its button" if p.get("button") else ""), p.get("since", "")) for p in phone.phones]


def _workspace(b) -> Path:
    return b.cfg.path(b.cfg.codex.get("workspace", "./workspace"))


def _signature_files(b):
    from .sign_it import FILE

    path = b.sign_it.file if getattr(b, "sign_it", None) else _workspace(b).parent / "voices" / FILE
    return [path, path.with_suffix(".png.tmp")]


def _local_place(b):
    from .phone_places import local_record

    return [local_record(_workspace(b))]


K = Kind
KINDS = (
    K("essay", "asked", "School layout rules", "The font, size, spacing, margins and whether to include your name in the header.", "essay", (".jarvis_essay.json",),
      lambda e: [_row("layout", e.rules.describe())] if e.rules else [], wipe=lambda e: e.forget()),
    K("facts", "you", "What I've picked up about you", "Lasting things you mentioned while talking to me, in your own words.", "", (".jarvis_memory.json",),
      _fact_rows, _drop_facts_or_waiting, _wipe_facts, part="facts", unit="thing"),
    K("corrections", "you", "What you've corrected", "“Stop showing me that.” What I do differently since, and what you said.", "corrections", (".jarvis_corrections.json",),
      lambda c: [_row(x.id, f"{x.spoken} (“{x.said}”)", _day(x.at)) for x in reversed(c.items)], lambda c, ids: c.remove(ids), part="corrections", unit="correction",
      note="I go back to doing it as before."),
    K("taste", "you", "How you like things written", "Learned from what you change in emails, messages and documents I wrote. Your changes wait here until I've looked at them, and a document I made stays for a week.", "taste", (".jarvis_taste.json",),
      _taste_rows, _drop_taste, lambda t: t.wipe(), part="taste", unit="thing", note="I write as I did before, until you change it that way again."),
    K("notes", "you", "What you told me to remember", "Your notes.md: names, places and whatever you said “remember” about.", "", (),
      _note_rows, _drop_notes, at=lambda b: [b.notes.path], part="notes", unit="line"),
    K("people", "you", "People you message", "Numbers and usernames I found or you gave me, in contacts.md. For ten minutes I can read back a WhatsApp I sent for you from memory on this computer.", "actions.messages.contacts", (),
      lambda c: [_row(_id(line), line.lstrip("-* ")) for _, line in _people_lines(c)[1]], _drop_people, at=lambda b: [b.actions.messages.contacts.path], unit="person"),
    K("sources", "you", "Essay sources", "Highlighted words, the pages you read and their references, grouped by project.", "sources", (".jarvis_sources.json",),
      lambda s: [_row(x["id"], f"{x['project']} — {x['title']}") for x in s.items], lambda s, ids: s.drop(ids), unit="quote"),
    K("reusable_texts", "you", "Saved texts", "Words you asked me to keep and paste again, with any gaps you left open.", "reusable_texts", (".jarvis_reusable_texts.json",),
      lambda t: [_row(k, v["name"]) for k, v in t.rows()], lambda t, ids: t.take_in({k: None for k in ids}), part="reusable_texts", unit="text"),
    K("my_notes", "you", "Notes you spoke", "“Note this down.” They are in My notes.txt, in your Documents.", "my_notes", (),
      lambda n: [_row(_id(at), text, _time(at)) for at, text in reversed(n.snapshot().items())],
      lambda n, ids: [n.put(at, None) for at in n.snapshot() if _id(at) in ids], at=lambda b: [b.my_notes.path], part="my_notes", unit="note"),
    K("places", "you", "Your places", "Where home and the other places are that I work out drives to.", "leaving", (".jarvis_leaving.json",),
      lambda x: [_row(_id(name), f"{name[:1].upper()}{name[1:]}: {v['label'] or 'saved'}") for name, v in x.places.items()], _drop_places, part="places", unit="place"),
    K("voice", "you", "How your voice sounds", "A row of numbers that tells your voice from others. No recording is kept.", "my_voice", (".jarvis_my_voice.json",),
      wipe=_wipe_voice, count=lambda v: len(v.prints) + len(v.first) + len(v.also), note="I learn it again as you talk to me, unless you switch that off."),
    K("recorded_voice", "you", "The voice you recorded for me", "A row of numbers that lets me speak in it, because you asked me to. The sound of you reading isn't kept.", "voice_recording", (".jarvis_recorded_voice.npz",),
      wipe=lambda r: r.forget(), count=lambda r: int(r.voice.here or r.voice.folder.exists()), unit="voice", note="I go back to my own voice, and you would have to read the lines again. What I downloaded for it, about 2 GB, goes too."),
    K("signature", "you", "Your signature", "The one you drew on your phone or iPad. I put it on a copy of a PDF when you ask me to and have seen the page.", "sign_it", (),
      wipe=lambda s: s.forget(), count=lambda s: int(s.have()), at=_signature_files, unit="signature", note="You would have to draw it again. PDFs you've signed stay as they are."),
    K("room_ears", "you", "What I listen for in the room", "Other names people call you, and rows of numbers that tell your doorbell from other sounds. No sound is kept.", "room_ears", (".jarvis_room_ears.json",),
      lambda e: [_row(_id(k), said) for k, said in e.kept()], lambda e, ids: e.drop({k for k, _ in e.kept() if _id(k) in ids}), lambda e: e.forget(), unit="thing"),
    K("mood", "you", "How you usually talk", "How fast and how loud on average, to tell when you're in a hurry. No sound and no words.", "moods", (".jarvis_mood.json",),
      wipe=lambda m: m.forget(), count=lambda m: int(bool(m.pace.n)), note="I learn it again as you talk to me, unless you switch that off."),
    K("heard", "you", "Names I misheard", "What I heard, and who or what you meant. I also read Mac Contacts on request. I keep only names from there, until I close. Set mac_contacts.enabled to false and restart to switch it off.",
      "", (".jarvis_heard_names.json", ".jarvis_heard_as.json"), _heard_rows, _drop_heard, unit="name"),
    K("misheard", "you", "Words I misheard", "What I heard, and what you had said. Learned when you put me right.", "what_heard", (".jarvis_heard_words.json",),
      lambda w: [_row(_id(k), said) for k, said in w.rows()], lambda w, ids: w.drop([k for k, _ in w.rows() if _id(k) in ids]), unit="thing"),

    K("which", "you", "Which one you mean", "Who “Omar” is when you know two, for each way of writing to him. I ask again once it's deleted.", "actions.right_names", (".jarvis_right_names.json",),
      lambda r: [_row(_id(k), f"“{v['said']}” is {v['name']}, {dict(whatsapp='on WhatsApp', discord='on Discord').get(v['way'], 'by email')}") for k, v in reversed(r.kept.items())],
      lambda r, ids: r.drop([k for k in r.kept if _id(k) in ids]), unit="name"),

    K("talk", "did", "Our conversations", "What you asked and what I answered, for two weeks. Off the record, I keep no conversation. Private undo lasts only until restart. Passwords, what others wrote to you and the words of a double-check are left out. Recent file choices work for two minutes in memory. Clearing this also forgets those choices, the last readback, retry and document comparison. Any Word report you saved stays in place.", "", (".jarvis_cache.json",),
      _talk_rows, _drop_talk, _wipe_talk, count=lambda b: len({d for d, _, _ in b.log._files()}), at=lambda b: [p for _, _, p in b.log._files()], unit="day",
      note="What you deleted elsewhere on this page may still be in here, in the words you used at the time. "
           "Clearing this removes the timeline preview and the recent word list from memory. Saved timeline pictures, tables and slides stay in your files. "
           "Lab readings stay in memory for follow-ups. Clearing our conversation clears the table and graph. Excel files stay where you saved them."),
    K("newsletters", "did", "Newsletter requests and rules", "A fingerprint for each list and account, the date and the outcome. No message text or links.", "", (".jarvis_newsletters.sqlite",),
      wipe=lambda b: newsletter_history(b).forget(), note="Deleting these stops local newsletter rules and lets a later review offer the same unsubscribe again."),
    K("habits", "did", "Your habits", "What you open and ask for, with local times and offsets, over four weeks.", "habits", (".jarvis_habits.json",),
      lambda h: [_row(_id(k), f"{v['name']}, {len(v['at'])} time{'s' * (len(v['at']) != 1)}", _day(v["at"][-1])) for k, v in sorted(h.things.items(), key=lambda kv: -len(kv[1]["at"]))],
      _drop_habits, lambda h: h.forget(), unit="thing"),
    K("time", "did", "Where your time went", "Minutes in each app, website and game, for two weeks.", "my_day", (".jarvis_my_day.json",), _time_rows, _drop_days, unit="day"),
    K("open", "did", "What you had open", "Files, notes and pages, for a week, to bring them back.", "whats_open", (".jarvis_open.json",), _open_rows, _drop_open, unit="sitting"),
    K("pc_changes", "found", "What changed on this computer", "Programs, drivers and settings that changed in the last two months, and how they are now to compare with: names and versions, on this computer.", "changed", (".jarvis_pc_changes.json",),
      lambda c: [_row(i, words, _day(at)) for i, words, at in c.rows()], lambda c, ids: c.forget(ids), lambda c: c.wipe(), unit="change", note="Nothing on the computer changes. Deleting all of it means I start afresh."),
    K("move", "did", "Work waiting to move", "The list you asked me to keep here for today, until the linked computer is on.", "move_to_other", (".jarvis_move.json",), wipe=lambda m: m.forget()),
    K("tab_lists", "found", "Saved tab lists", "The titles and addresses you asked me to keep, grouped by subject on this computer.", "tab_cleaner", (".jarvis_tab_lists.json",),
      lambda s: [_row(r["id"], ", ".join(p["title"] for p in r["pages"]), _day(r["at"])) for r in reversed(s.lists())], lambda s, ids: s.forget(ids), unit="list"),
    K("mods", "did", "Mods I put into games", "Which mod, from where, and which files went where, so that I can take it out again, with copies of your saves in workspace/mods.", "mods", (".jarvis_mods.json",),
      lambda m: [_row(r["id"], f"{r['name']} in {r['game']}", _day(r["at"])) for r in m.rows()], lambda m, ids: m.forget(ids), lambda m: m.forget(), unit="mod",
      note="The mods stay in the games, but I can't take them out any more. Deleting all of it deletes the copies of your saves too."),
    K("tuned_games", "did", "Games I tuned", "What I changed to make a game run smoother, and its frame rate before and after.", "game_tuner", (".jarvis_game_tuner.json",),
      lambda t: [_row(r["id"], f"{r['game']}: {', '.join(dict.fromkeys(c['says'] for c in r['changes']))}", _day(r["at"])) for r in t.rows()], lambda t, ids: t.forget(ids), unit="game",
      note="The settings stay as they are, and I can't put them back any more."),
    K("had_open", "did", "Sites and files, for a month", "What was in front and when, to find it again: “what was that site I saw on Tuesday?” Names and addresses, never private windows, mail or chats.", "had_open", (".jarvis_had_open.json",),
      _had_open_rows, lambda h, ids: h.drop_ids(ids, _id), lambda h: h.wipe(), unit="thing", note="They go from “What you had open” too."),
    K("week", "did", "Your week", "Games played and schoolwork handed in, for your Friday film.", "week", (".jarvis_week.json",), _week_rows, _drop_week, unit="thing"),
    K("diary", "did", "Your diary", "A few lines I write about each day, and what you had me put in. A model makes them from what you studied, played, planned and asked me. Kept until you delete them.", "diary", (".jarvis_diary.json",),
      _diary_rows, _drop_diary, lambda d: d.wipe(), part="diary", unit="day"),
    K("study", "did", "Study sessions", "What you studied and for how long.", "focus", (".jarvis_study.json",),
      lambda f: [_row(_id(e["start"]), f"{e['subject'] or 'Studying'}, {_hours(e['seconds'])}", _day(e["start"])) for e in reversed(f.log)], _drop_study, unit="session"),
    K("deeds", "did", "What I did for you",
      "For “undo that” and “what did you do today?”, for two weeks. For one day I keep undo details such as display preferences, button IDs, folder identities, file paths and fingerprints. Clipboard text, button text, saved texts, little tool entries and edited captions stay out of the undo file. For flashcards I keep deck IDs, checksums and review dates. A print receipt contains a random title, job number and printer fingerprint. For PDF copies, Word conversions, GIFs and recording edits I keep paths and file details, "
      "never passwords or sound. Stamped PDFs stay beside the originals. For a keyboard fix I record only that I did it. The keyboard check and Excel undo copies, on Windows and Mac, stay in memory until undo, deletion of the entry or restart. "
      "Word edits on a Mac keep the original passage and its formatting in memory only, until I close or you forget the edit. "
      "For copies made after comparing folders I keep the new paths, file identities and fingerprints for undo. "
      "For photo collages I keep the JPEG path and file details for undo. The original paths stay in memory for another layout. "
      "Exported tables stay in the folder for finished files. Joined and cleaned workbooks stay beside the originals. "
      "For a cleaned table I keep the undo path and file details in memory until restart. Undo moves that copy into the workspace’s undone folder.", "deeds", (".jarvis_deeds.json",),
      lambda d: [_row(_id(i.at, i.did), i.did[:1].upper() + i.did[1:], _time(i.at)) for i in reversed(d.items) if not i.private], _drop_deeds, _wipe_deeds, unit="thing",
      note="Nothing is undone. I only forget that I did it, so I can't take it back any more. "
           "GIFs stay beside the original videos. Screen recordings, including any sound you asked for, stay in Movies on Mac or Videos on Windows."),
    K("double_files", "did", "Duplicate file review", "Original paths, bin names and file fingerprints for undo after you approve a move. You can undo for 24 hours. The recovery journal can keep those details longer, until you forget them or a later cleanup removes them.", "double_files", (".jarvis_double_files",),
      wipe=lambda f: f.forget(), ask="Forget the file review and its undo records?", note="Your files stay where they are, including any in the bin."),
    K("double_photos", "asked", "Photo review", "Local photo fingerprints, small colour samples, dates, GPS positions, focus scores and paths for undo.", "double_photos", (".jarvis_photo_review",),
      wipe=lambda f: f.forget(), ask="Forget photo comparisons and their undo records?", note="This stops the scan and leaves your photos and the bin alone."),
    K("photo_finder", "asked", "Your photo index", "Dates, approximate locations, city and file fingerprints and searchable numbers from Pictures, approved screenshots and Mac Photos. Includes Photos fingerprints and your permission choice. Only here.", "photo_finder", (".jarvis_photos",),
      wipe=lambda f: f.forget(), ask="Delete the photo index and its model?", note="Stops the search and forgets my permissions. macOS keeps its own Photos setting. Your originals and Desktop copies stay where they are."),
    K("screenshots", "asked", "Your screenshot index", "Names, dates and searchable text from the screenshots I read on this computer, never a password or code.", "screenshots", (".jarvis_screenshots.sqlite3",),
      lambda s: s.rows(), lambda s, ids: s.forget(ids), lambda s: s.forget(), unit="screenshot", note="Deleting an entry also forgets its old name and undo, and I don't read that picture again. Deleting all of them ends the search. The pictures stay in their folders."),
    K("versions", "asked", "Older file versions", "The files and folders I watch and the size of each history. Identical copies share space on this computer.", "versions", ("versions",),
      lambda v: v.rows(), lambda v, ids: v.forget(ids), lambda v: v.forget(), at=lambda b: [b.versions.store.index], unit="history",
      note="Deleting a history also removes its restore undo. Your working files stay where they are."),
    K("self_backup", "asked", "Sunday backups of Jarvis", "The chosen folder and which three locked files I made there. I never keep the password.",
      "self_backup", (".jarvis_self_backup.json",), wipe=lambda it: it.forget(), note="Stops Sunday backups and clears restore undo. The locked files stay where you put them."),
    K("backups", "asked", "What I back up", "The files with a second copy, where it is, and what you asked me to add or leave out.", "backups", (".jarvis_backups.json",),
      lambda b: [_row(_id("backup", p), text, _time(at) if at else "") for p, text, at in b.rows()], lambda b, ids: b.forget([p for p, _, _ in b.rows() if _id("backup", p) in ids]), lambda b: b.forget(), unit="file",
      note="The copies themselves are yours and stay in the folder “Jarvis backup”. I leave out what you delete here."),
    K("wifi", "asked", "Devices on your home Wi-Fi", "Which network is your home, what has been on it, and the names you gave. Found by looking round it, and kept on this computer.", "wifi", (".jarvis_wifi.json",),
      lambda w: [_row(_id("wifi", id), text, _day(at) if at else "") for id, text, at in w.rows()], lambda w, ids: w.forget([id for id, _, _ in w.rows() if _id("wifi", id) in ids]), lambda w: w.forget(), unit="device",
      note="One that is still there turns up again, without its name. Without your home network I look at nothing until you've told me again."),
    K("dictations", "did", "What you dictated", "The last 50 things you had me type.", "dictation.past", (".jarvis_dictations.json",),
      lambda p: [_row(_id(i["at"]), i["text"], _time(i["at"])) for i in reversed(p.items)], _drop_dictations, unit="dictation"),
    K("rewind", "did", "Your screen, the last hour", "Pictures only in memory. Say “keep my screen” to start. They go after an hour, when you turn it off or when I close. On a Mac a lock or a long sleep clears them too. No search index is kept.", "rewind", (),
      lambda r: [_row(_id("screen", s), text, _time(datetime.fromtimestamp(at).isoformat())) for s, text, at in r.rows()], _drop_rewind, wipe=lambda r: r.wipe(), unit="stretch",
      note="Deleting them doesn't turn it off."),
    K("copy_picture", "did", "Print just copied", "In memory for a minute for a follow-up. Clearing it leaves your clipboard alone.", "copy_picture",
      wipe=lambda c: c.forget(), count=lambda c: int(bool(c.recent))),
    K("what_colour", "did", "Colour under the pointer", "Just the RGB values for up to a minute. Clearing them leaves the clipboard alone.", "what_colour",
      wipe=lambda c: c.forget(), count=lambda c: int(c.recent is not None)),
    K("copied", "did", "What you copied today", "Only in memory. It goes at 4 AM, or when I'm closed.", "copied", (),
      lambda c: [_row(_id(id(i)), i.text or ", ".join(map(str, getattr(i, "files", None) or ())) or "A picture") for i in reversed(c.items)], _drop_copied, unit="thing"),

    K("reminders", "asked", "Reminders, timers and alarms", "Local times and the exact deadlines of waits still to come. Private reminders stay on this computer.", "reminders", (".jarvis_reminders.json",),
      lambda r: [_row(_id(x.kind, x.instant or x.due, x.what), ("Private " + x.kind) if x.private else x.what or x.kind.capitalize(), x.place or _time(x.at.isoformat())) for x in r.items],
      lambda r, ids: r.take_in([], lambda x: _id(x.kind, x.instant or x.due, x.what) in ids), part="reminders", unit="reminder", note="These won't go off."),
    K("repeats", "asked", "Jobs that repeat", "What I do or say by myself at set times.", "repeats", (".jarvis_repeats.json",),
      lambda r: [_row(j.id, j.what, f"Next {_time(j.at.isoformat())}" if j.due else "") for j in r.items], lambda r, ids: r.take_in(dict.fromkeys(ids)), part="jobs", unit="job",
      note="I stop doing these."),
    K("one_jobs", "asked", "Jobs for later", "What I do by myself once, at a time you set, and what came of the last ones.", "one_jobs", (".jarvis_one_jobs.json",),
      lambda o: [_row(i.id, i.what, _time(i.due) if i.state in ("asking", "waiting", "missed") else "Done" if i.state == "done" else "Not done" if i.state == "failed" else "On it now") for i in o.items], _drop_one_jobs, unit="job",
      note="Those still to come won't be done."),
    K("reactions", "asked", "When something happens", "What I'm waiting for, and what I do then.", "reactions", (".jarvis_reactions.json",),
      _reaction_rows, lambda r, ids: r.forget(set(ids)), unit="thing", note="I stop waiting for these."),
    K("offline_later", "asked", "Waiting for the internet", "The words and time of requests you kept here, including finished messages and their destinations.", "offline_later", (".jarvis_offline.json",),
      lambda x: [_row(key, words, _time(when)) for key, words, when in x.rows()], lambda x, ids: x.forget(ids), unit="request", note="These won't run when the internet returns."),
    K("later", "asked", "Messages waiting to go", "Delivery times, including exact deadlines for waits. For Outlook drafts I keep a fingerprint of recipients, content and attachment details to check before sending.", "later", (".jarvis_later.json",),
      lambda x: [_row(i.id, f"{i.called[:1].upper()}{i.called[1:]}: {i.text}", _time(i.at.isoformat())) for i in x.items], _drop_later, part="later", unit="message", note="These won't be sent."),
    K("trackers", "asked", "What I track for you", "Lists such as your applications, with their dates and steps.", "trackers", (".jarvis_trackers.json",),
      lambda t: [_row(k, f"{t.kept.get(k.partition('|')[0], {}).get('name', '')}: {v['name']}".lstrip(": ") if "|" in k else f"{v['name']} (the list)", v.get("due", "")) for k, v in t.kept.items()],
      lambda t, ids: t.take_in({k: None for k in t.shareable() if k in ids or k.partition("|")[0] in ids}), part="trackers", unit="thing"),
    K("group_projects", "asked", "Your group projects", "Who is in them, the jobs, who has which, and when I wrote a reminder.", "group_projects", (".jarvis_group_projects.json",),
      lambda g: [_row(k, f"{v['list']}: {v['name']}" if "|" in k else f"{v['name']} (with {', '.join(v['people']) or 'nobody yet'})", v.get("due", "")) for k, v in g.kept.items()],
      lambda g, ids: g.take_in({k: None for k in g.shareable() if k in ids or k.partition("|")[0] in ids}), part="group_projects", unit="thing"),
    K("bills", "asked", "Bills you split", "Who paid, for what, who shared it, and who has paid back.", "bills", (".jarvis_bills.json",),
      lambda b: [_row(k, b.line(v), _day(v["day"])) for k, v in reversed(b.kept.items())], lambda b, ids: b.take_in(dict.fromkeys(ids)), part="bills", unit="bill",
      note="Who owes whom is worked out again without them."),
    K("run_out", "asked", "What runs out, and when", "Passports, warranties and forms, with the day. Never a number.", "run_out", (".jarvis_run_out.json",),
      lambda r: [_row(k, v["name"], v["on"]) for k, v in r.kept.items()], lambda r, ids: r.take_in(dict.fromkeys(ids)), part="run_out", unit="date"),
    K("missions", "asked", "Your missions", "The big plans I made for you: places, days, costs and jobs.", "missions", (".jarvis_missions.json",),
      lambda s: [_row(m["id"], m["name"] or m["request"], _day(m["made"])) for m in reversed(s.missions)], lambda s, ids: [s.forget(m) for m in list(s.missions) if m["id"] in ids], unit="mission", note="The files I made for them stay where they are."),
    K("bag", "asked", "Your school bag", "What goes with which lesson or day.", "bag", (".jarvis_bag.json",),
      lambda s: [_row(k, v["what"], v["subject"] or v["on"]) for k, v in s.items.items()], lambda s, ids: s.take_in(dict.fromkeys(ids)), part="bag", unit="thing"),
    K("trips", "asked", "Trips", "Where you're going, when, and your packing list.", "trips", (".jarvis_trips.json",),
      lambda t: [_row(x["id"], x["place"], _day(x["start"]) if x.get("start") else "") for x in t.trips], _drop_trips, unit="trip"),
    K("gatherings", "asked", "Times you're arranging", "Who you asked, and what they answered.", "actions.gather", (".jarvis_find_time.json",),
      lambda g: [_row(_id(x.what, x.asked_at, x.words), f"{x.name[:1].upper()}{x.name[1:]} with {', '.join(p.name for p in x.guests)}", _day(x.asked_at)) for x in g.items], _drop_gatherings, unit="plan"),
    K("group_questions", "asked", "Group questions", "Who I asked separately on WhatsApp, the question and send status. Their words stay out of the file.", "actions.group_questions", (".jarvis_group_questions.json",),
      lambda g: [_row(q.key, f"{q.request.words} ({', '.join(m.person.label for m in q.people)})", _day(q.start)) for q in reversed(g.items)],
      lambda g, ids: g.forget(ids), unit="question", note="I stop watching for those answers. Your WhatsApp messages stay where they are."),
    K("answers", "asked", "Answers I'm waiting for", "What I asked someone for you on WhatsApp, and when I follow up.", "actions.answers", (".jarvis_answers.json",),
      lambda a: [_row(q.key, f"{q.name}, about {q.topic}", _day(q.sends[0].at) if q.sends[0].at else "") for q in a.items], _drop_answers, unit="question", note="I stop waiting and following up."),
    K("busy_replies", "asked", "Whom I answer while you're busy", "People you had me answer on WhatsApp, when I last did, and who wrote that you haven't heard about.", "actions.busy", (".jarvis_busy_replies.json",),
      lambda b: [_row(i, n) for i, n in {**{u["id"]: u["name"] for u in b.untold}, **{p["id"]: p["name"] for p in b.people}}.items()], lambda b, ids: b.forget(ids), unit="person", note="I stop answering them."),
    K("hands_free", "asked", "Who can talk to me on WhatsApp", "People you turned hands-free on for, whether I still need to check for a stop after a pause, what was written in that chat, the files they sent and what I made of them.", "actions.hands_free", (".jarvis_hands_free.json",),
      lambda h: [_row(p["id"], p["name"], "on" if p["since"] else "over") for p in h.people], lambda h, ids: h.forget(ids), at=lambda b: [b.actions.hands_free.path, b.actions.hands_free.folder], unit="person",
      note="They can't talk to me any more, and their files here are deleted. The WhatsApp chat itself stays."),
    K("routines", "asked", "Routines", "Jobs I learned from you, or saw you ask for more than once.", "pipelines", (), _routine_rows, _drop_routines, _wipe_routines,
      at=lambda b: [b.pipelines.path], unit="routine"),
    K("the_rest", "did", "The last list", "Items done and left, names and cell values for carrying on and undo.", "shown.rest", (".jarvis_the_rest.json",),
      lambda r: [_row(*entry)] if (entry := r.saved_entry()) else [], lambda r, ids: r.forget(ids), unit="list"),
    K("shown", "asked", "Jobs you showed me", "The steps of what I watched you do.", "shown", (".jarvis_shown.json",),
      lambda s: [_row(t.id, t.name, _day(t.made)) for t in s.items], _drop_shown, _wipe_shown, unit="job"),
    K("held_place", "asked", "Your held place", "The windows you asked me to hold, and where they go.", "workspaces.held", (".jarvis_held_place.json",),
      lambda h: [_row("place", h.description() or "Unreadable held place")] if h.place or h.unreadable else [], lambda h, ids: h.forget() if "place" in ids else None, unit="place"),
    K("kept_back", "asked", "What waits until you stop sharing", "Reminders, news and answers I didn't say while you shared your screen. Gone once you've asked what you missed.", "screen_share", (".jarvis_kept_back.json",),
      lambda s: [_row(_id(n), n) for n in s.news], lambda s, ids: s.drop_news({n for n in s.news if _id(n) in ids}), wipe=lambda s: s.drop_news()),
    K("clean_slate", "did", "Windows from the clean slate", "What I closed and put aside, to bring it back, for two weeks at most.", "clean_slate.held", (".jarvis_clean_slate.json",),
      lambda h: [_row("place", h.description() or "Unreadable list of windows")] if h.place or h.unreadable else [], lambda h, ids: h.forget() if "place" in ids else None, unit="list"),
    K("shortcuts", "asked", "Apple shortcuts you approved", "The name and identifier of each shortcut you let me run on this Mac.", "apple_apps.shortcuts", (".jarvis_shortcuts.json",),
      lambda s: [_row(key, name) for key, name in s.approvals().items()], lambda s, ids: s.drop(ids), unit="shortcut",
      note="Forgetting permission makes me ask again. Your shortcuts stay in Shortcuts."),
    K("layouts", "asked", "Window layouts", "Which windows went where, and the pages in them.", "workspaces", (".jarvis_layouts.json",),
      lambda w: [_row(_id(k), k) for k in w.layouts], _drop_layouts, unit="layout"),
    K("own_monitor", "asked", "My own monitor", "Which one you gave me to work on.", "actions.screen.own", (".jarvis_own_monitor.json",),
      lambda o: [_row("monitor", o.kept.get("said") or o.kept["name"])] if o.kept else [], lambda o, ids: o.forget(), unit="monitor"),
    K("watches", "asked", "Who and what I watch for", "People whose messages I speak up about, IDs of emails already announced (including Apple Mail), web pages, windows and football matches.", "", (".jarvis_mail_watch.json", ".jarvis_whatsapp.json", ".jarvis_page_watch.json", ".jarvis_screen_watch.json", ".jarvis_match.json"),
      _watch_rows, _drop_watches, unit="watch"),
    K("topics", "asked", "What your newspaper follows", "Topics you asked for.", "paper", (".jarvis_paper.json",), lambda p: [_row(_id(t), t) for t in p.kept["topics"]], _drop_topics, unit="topic"),
    K("needle", "asked", "Your needle", "The playlist for “drop my needle”.", "needle", (".jarvis_needle.json",), lambda n: [_row(_id(n.playlist), n.playlist)] if n.playlist else [], _drop_needle, unit="playlist",
      note="I ask again which one it is."),
    K("taught", "asked", "Skills you taught me", "What you want done, in your own words, and what you say for it.", "skill_maker", (".jarvis_taught_skills.json",), _taught_rows, _drop_taught, unit="thing",
      note="A skill whose file you changed yourself stays in your skills folder."),
    K("dreams", "asked", "Worlds I built for you", "Each world, and what you asked for.", "dreams", (".jarvis_dreams.json",),
      lambda d: [_row(w["id"], w["raw"]["title"], _day(w["made"])) for w in reversed(d.worlds)], lambda d, ids: d.forget(set(ids)), unit="world"),
    K("gadgets", "asked", "Little tools I built you", "Each tool, and what you typed into it.", "gadgets", (".jarvis_gadgets.json",),
      lambda g: [_row(k, t["name"] + (", which you deleted" if t["gone"] else ""), _day(t["gone"] or t["made"])) for k, t in reversed([*g.gone.items(), *g.tools.items()])],
      lambda g, ids: [g.forget(k) for k in [*g.tools, *g.gone] if k in ids], unit="tool", note="One you had me delete stays here for two days, for “undo that”."),
    K("gadget_apps", "asked", "Apps I made of them", "Each app on this computer that began as a little tool, with what you typed into it there.", "gadgets.apps.apps", (),
      lambda a: [_row(k, x["name"] + (", which you deleted" if x["gone"] else "")) for k, x in reversed(a.kept.items())],
      lambda a, ids: [a.remove(k, for_good=True) for k in list(a.kept) if k in ids], at=lambda b: [b.gadgets.apps.apps.home], unit="app",
      note="Close it first, or what you typed goes the next time I start."),
    K("palaces", "asked", "Memory palaces I built you", "The facts from your notes, what stands for each, and how your tests in it went.", "palaces", (".jarvis_palaces.json",),
      lambda p: [_row(k, x["title"] + (", which you deleted" if x["gone"] else ""), _day(x["gone"] or x["made"])) for k, x in reversed([*p.gone.items(), *p.palaces.items()])],
      lambda p, ids: [p.forget(k) for k in [*p.palaces, *p.gone] if k in ids], unit="palace", note="One you had me delete stays here for two days, for “undo that”."),
    K("character", "asked", "The character you made", "The name, the manner, the voice and the lines.", "maker_of_characters.own", (".jarvis_character.json",),
      lambda o: [_row("own", f"{o.design['name']}, {o.design['trait'] or 'a character of your own'}")] if o.design else [], lambda o, ids: o.put(None), unit="character", note="“Undo that” brings it back, until I'm closed."),
    K("designs", "asked", "What I designed with you", "Each design, with its older versions.", "workshop", (".jarvis_designs.json", ".jarvis_scans"),
      lambda w: [_row(k, t["name"] + (", which you deleted" if t["gone"] else ""), _day(t["gone"] or t["made"])) for k, t in reversed([*w.gone.items(), *w.designs.items()])],
      lambda w, ids: [w.forget(k) for k in [*w.designs, *w.gone] if k in ids], unit="design", note="A scanned one goes with its scan. The film never leaves your phone, and I delete the pictures from it as soon as the hologram is made. Files I saved for the printer stay in your documents. One you had me delete stays here for two days, for “undo that”."),
    K("pacing", "asked", "Daily plan usage", "Deadlines, balances, resets, reminders and measured changes for large jobs.", "services.pacing",
      (".jarvis_pacing.json",), wipe=lambda p: p.wipe(), note="This stops pacing and clears the estimates."),
    K("playlists", "asked", "Playlists I made you", "What you asked for, and the songs.", "playlists", (".jarvis_made_playlists.json",),
      lambda m: [_row(_id(p.uri), f"{p.name}: {p.what}" if p.what else p.name, _day(p.at)) for p in reversed(m.made)], _drop_playlists, unit="playlist",
      note="They stay in your Spotify."),

    K("spending", "found", "Spending", "Your chosen mailbox, purchases, receipts to review, confirmed senders and corrections.", "spending", (".jarvis_spending.json",), wipe=lambda s: s.wipe(),
      note="This stops receipt checks and clears the card. Spreadsheets you asked for stay where you saved them."),
    K("chase_emails", "asked", "Email replies you're waiting for", "Who, subject, Outlook identifiers, sent time, deadline and alert status on this computer.",
      "chase_emails", (".jarvis_chase_emails.json",), lambda c: [_row(w.id, f"{w.mail.label} ({w.mail.address})", _time(w.due)) for w in c.items],
      lambda c, ids: c.drop(ids), unit="email watch", note="I stop checking for these replies. Your emails stay in Outlook."),
    K("orders", "found", "Parcels and subscriptions", "From the order emails in your mailbox.", "orders", (".jarvis_orders.json",), _order_rows, _drop_orders, _wipe_orders, unit="order",
      note="Ask about a parcel again and I read your order emails again."),
    K("school", "found", "Your schoolwork", "The last I read from Toddle: homework, lessons and tests, and which marks and comments I have told you about.", "", (".jarvis_toddle.json", ".jarvis_ia_dates.json", ".jarvis_marks.json"), wipe=_wipe_school,
      note="I read it again when you next ask. Sign out below to stop that."),
    K("ias", "found", "Your IAs", "Topics, drafts, dates and steps.", "", (".jarvis_ias.json",), wipe=lambda b: _wipe_ias(b), count=lambda b: sum(map(len, b.ias.kept.values())) if b.ias else 0,
      note="Your documents stay where they are."),
    K("guard", "found", "Who touched your computer", "While I was guarding it: when, and a photo from the webcam. They stay on this computer, and go by themselves after thirty days.", "guard", (".jarvis_guard.json", ".jarvis_guard_photos"),
      lambda g: [{**_row(s["id"], "Someone was here, and I locked it" if s["locked"] else "Someone was here", _time(datetime.fromtimestamp(s["at"]).isoformat())), **({"photo": s["id"]} if s["photo"] else {})} for s in reversed(g.seen)],
      lambda g, ids: g.forget(ids), lambda g: g.forget(), unit="visit", note="Your guard PIN stays. Say “forget my guard PIN” for that."),
    K("flashcards", "found", "Your flashcards", "Questions or word list terms, answers, sources and when to review them again.", "flashcards", (".jarvis_flashcards.json",),
      lambda f: [_row(d["id"], d["title"]) for d in f.decks], lambda f, ids: f.forget(ids), unit="deck", note="Anki exports and Word files in the Word lists folder stay where they are."),
    K("quiz", "found", "Quiz results", "How you did in each topic.", "quiz", (".jarvis_quiz.json",), wipe=_wipe_quiz, count=lambda q: sum(map(len, q.record.topics.values()))),
    K("mock_exam", "found", "Your latest mock exam", "The questions and mark scheme I wrote from your revision notes.", "mock_exam", (".jarvis_mock_exam.json",),
      lambda m: [_row("latest", m.paper["name"])] if m.paper else [], wipe=lambda m: m.forget(), unit="paper", note="The two Word documents stay in your Mock exams folder."),
    K("past_papers", "found", "Past papers I marked", "Your marks, and where you lost them and why. The photos aren't kept.", "past_papers", (".jarvis_past_papers.json",),
      lambda p: [_row(k["id"], f"{k['name']}: {k['got']} of {k['of']}", _day(k["at"])) for k in p.kept], lambda p, ids: p.forget(ids), unit="paper"),
    K("exam_season", "found", "Your revision plan", "Your exam dates, how much you revise a day, and which blocks you have done.", "exam_season", (".jarvis_exam_season.json",), wipe=lambda s: s.forget(),
      count=lambda s: sum(len(s.kept[part]) for part in ("exams", "found", "hours", "done")), note="Your marks stay, under quiz results and past papers."),
    K("explain_later", "found", "Things to explain later", "What you saved because it confused you: the words you highlighted, or a picture of your screen. Deleted once I've explained it.", "explain_later", (".jarvis_explain_later.json", "explain_later"),
      lambda x: [_row(i["id"], x.label(i), _day(i["at"])) for i in reversed(x.items)], lambda x, ids: x.drop(ids), lambda x: x.forget(), unit="thing"),
    K("hum_tracks", "found", "Tracks you hummed", "The finished music and editable notes of each tune.", "hum_tracks", (),
      lambda h: [_row(k, data["name"]) for k, data in h.records()], lambda h, ids: h.forget(ids), lambda h: h.forget(), unit="track"),
    K("presenting", "found", "Talks you practised", "How long each was, its topic, and how many words and umms. Not what you said.", "coach", (".jarvis_talks.json",),
      lambda c: [_row(_id("talk", r["at"]), f"{r.get('topic') or r.get('kind') or 'A talk'}, {round(r['seconds'] / 60, 1):g} min", _day(r["at"])) for r in reversed(c.record)],
      lambda c, ids: c.forget({r["at"] for r in c.record if _id("talk", r["at"]) in ids}), lambda c: c.forget(), unit="talk"),
    K("mind_maps", "asked", "Mind maps", "The ideas on each one. Not what you said while it grew.", "mind_maps", (".jarvis_mind_maps.json",),
      lambda m: [_row(k.key, f"{k.title}, {k.counted()}", _day(k.at)) for k in reversed(m.maps) if not k.empty], lambda m, ids: m.forget(set(ids)), unit="map",
      note="The ones you saved as a picture stay in your Documents."),
    K("speaking_partner", "found", "Languages you practised", "For each: the level I guess you are at, how long we talked, what you keep getting wrong with your words for it, and words I gave you. Not the conversations.", "partner", (".jarvis_partner.json",),
      _practised_rows,
      lambda p, ids: p.forget({code for code in p.kept if _id("practised", code) in ids}), lambda p: p.forget(), unit="language"),
    K("walk", "found", "Walkthrough", "Today's steps, sources and your place.", "walk", (".jarvis_walk.json",),
      wipe=lambda w: w.forget(), count=lambda w: int(bool(w.plan or w.busy)), note="Timers you started keep running."),
    K("jobs", "found", "Longer jobs", "What you had me research, write or run. A WhatsApp job keeps the selected chat ID when available. For speaker notes I keep the request, file locations and timing. The rehearsal stays out of the job record.", "",
      (".jarvis_research.json", ".jarvis_legion.json", ".jarvis_revisions.json", ".jarvis_lessons.json", ".jarvis_recording_notes.json", ".jarvis_video_captions.json", ".jarvis_skills.json", ".jarvis_errands.json", ".jarvis_plugins.json", ".jarvis_vault_jobs.json", ".jarvis_making.json", ".jarvis_design_jobs.json", ".jarvis_replays.json", ".jarvis_gadget_jobs.json", ".jarvis_podcasts.json", ".jarvis_palace_jobs.json", ".jarvis_reels.json", ".jarvis_deals.json", ".jarvis_new_pc.json", ".jarvis_scam_checks.json"), _job_rows, _drop_jobs, unit="job",
      note="The documents I made stay where they are. An episode goes with its recording."),
    K("projects", "found", "Your Claude projects", "The last I read of each, and the ideas I drew.", "", (".jarvis_projects.json",), wipe=_wipe_projects,
      count=lambda b: len(b.room.shots) + len(b.room.previews) if b.room else 0),
    K("documents", "asked", "Your document index", "Searchable passages and filenames, including alternate spellings of Arabic names. Only matching passages go with a question to a model.", "file_answers",
      (".jarvis_documents.db", ".jarvis_documents_allowed"), wipe=lambda a: a.forget(), note="This stops indexing and clears permission. Your documents stay."),
    K("index", "found", "The index of your notes", "The words of your vaults, including alternate spellings of Arabic names, for search.", "vault", (".jarvis_vaults.db",), wipe=_wipe_index,
      note="Your notes stay. I make the index again unless you switch vaults off."),
    K("cloud", "found", "Your conversation in the cloud", "The link of the Claude conversation where I put jobs that go on with this computer off.", "errands.cloud", (".jarvis_cloud.json",), wipe=lambda c: c.unlink(),
      count=lambda c: int(bool(c.session)), note="The conversation itself is in your Claude account, where you can delete it."),
    K("computer", "found", "This computer", "Which programs, Spotify playlists and big folders are on it.", "", COMPUTER, wipe=_wipe_computer, note="I look again when I need it."),
    K("setups", "found", "Computers I can set up again", "Which apps and settings each of yours has, for a new one: names only, no files and no passwords. I look again once a week.", "new_pc", (".jarvis_setups.json",),
      lambda n: [_row(k, f"{s['name']}: {len(s['apps']) + len(s['by_hand'])} apps", _day(s["at"])) for k, s in n.shareable().items()], lambda n, ids: n.forget(ids), lambda n: n.forget(), part="setups", unit="computer",
      note="A setup file you had me write stays where it is."),
    K("copies", "found", "Older copies", "Workspace copies from before you linked two computers, and files I couldn't read. Copies of settings, setup, reading and notes stay beside the originals.", "", (), lambda b: [_row(_id(p.name), p.name) for p in _copies(b)], _drop_copies, unit="copy"),

    K("chrome", "in", "My own Chrome", "Where you signed in to Gmail, Outlook, WhatsApp or Toddle for me. Includes the Gmail setup marker.", "actions.chrome", (), wipe=_wipe_chrome,
      at=lambda b: [b.actions.chrome.folder], note="This signs me out of all of them. WhatsApp on your phone may list me under Linked devices until you remove me there.", ask="Sign me out?", every=False),
    K("profiles", "in", "Browser profiles you said are yours", "The name of each, and the account it is signed in to.", "", (".jarvis_profiles.json",),
      lambda b: [_row(_id(p["name"], p["account"]), f"{p['name']}: {p['account'] or 'no account'}") for p in _profiles(b)], _drop_profiles, unit="profile",
      note="I ask again before I open one. The profile itself stays."),
    K("friends", "in", "Friends' Jarvises", "Who is connected with you, the keys to that, and what you've asked or sent each other that isn't settled yet, with what you plan together, whose computer you help with, which files go between you and who may talk to you on the walkie-talkie. Nothing said there is kept.", "friend_talk", (".jarvis_friends.json", ".jarvis_friend_asks.json", ".jarvis_friend_tricks.json", ".jarvis_friend_plans.json", ".jarvis_friend_help.json", ".jarvis_friend_beams.json", ".jarvis_friend_walkie.json"),
      lambda t: [_row(id, name, _day(datetime.fromtimestamp(since).isoformat())) for id, name, since in t.rows()], lambda t, ids: t.forget(ids), lambda t: t.forget_all(), unit="friend",
      note="They can't reach me any more, nor I them.", ask="Disconnect?"),
    K("game_server", "in", "Minecraft servers", "The name you play under, who may join yours and whose you may join, with the keys to that, and that you accepted Minecraft's licence. The world and its copies are yours, in workspace/minecraft.", "game_server", (".jarvis_game_server.json",),
      lambda g: [_row(_id(i), text) for i, text in g.rows()], lambda g, ids: g.forget([i for i, _ in g.rows() if _id(i) in ids]), lambda g: g.forget(), unit="thing", note="Whoever you delete can't get on your server until you invite them again. The world stays."),
    K("last_place", "in", "Last place", "The last label your iPhone reported and when. No coordinates.", "phone.places", (".jarvis_last_place.json",),
      lambda p: [_row("last", p.last["word"], _time(datetime.fromtimestamp(p.last["at"]).isoformat()))] if p.last else [],
      None, lambda p: p.forget(), at=_local_place, unit="place"),
    K("phone_buttons", "in", "Phone buttons", "The names, words and order you chose, and whether I suggested one.", "phone.buttons", (".jarvis_phone_buttons.json",),
      lambda b: [_row(i, words) for i, words in b.rows()], lambda b, ids: b.drop(ids), unit="item"),
    K("phones", "in", "Your phone and iPad", "Which may talk to me, their shortcut keys, receipt numbers and which place labels work. Recent answers stay in memory for retries. Send to Jarvis saves copies in Downloads, in From my phone.", "phone", (".jarvis_phone.json",), _phone_rows, None, lambda p: p.disconnect(), unit="phone",
      note="No phone can reach me until you connect one again.", ask="Disconnect?", every=False),
)
BY_KEY = {k.key: k for k in KINDS}

# Files in the workspace that say nothing about the user, or only how he is set.
PLAIN = {
    ".jarvis_lines.json": "which of my own ready-made lines I said last, so that I don't keep repeating myself. Nothing you said, and nothing about you",
    ".jarvis_whatsapp_drafts.json": "fingerprints of WhatsApp messages I am typing, until they have gone, so that I know my own words again if they get stuck",
    ".jarvis_text_attempts": "fingerprints of recent Messages attempts to prevent duplicate sends",
    # Jarvis.app also remembers the pinned quick box position in Mac preferences (QuickPosition).
    # Both quick boxes keep shortcuts and typed speech in settings.yaml. Neither keeps a separate chat history.
    # Windows uses window/Quick for WebView2's browser data. Pinning and attachments live in memory only.
    "app_window.json": "how Jarvis.app should open, including a quiet start in the top bar and a local access key valid for this run. The pinned quick box position is in Mac preferences",
    ".jarvis_later_sent": "receipts for scheduled messages to prevent a second send",
    ".jarvis_errands_sent": "receipts for errands to prevent a second send",
    ".jarvis_offline_sent": "random receipts to prevent a second attempt after a crash",
    "settings.yaml": "personal settings, including whether to show a job first. No waiting list is saved",
    ".jarvis_app_icon.json": "where his icon was put", ".jarvis_carried.json": "that earlier settings were kept", ".jarvis_briefed": "the day of the last good morning", ".jarvis_captions.json": "a setting", ".jarvis_centre.json": "which panels are where on the command centre", ".jarvis_changes.json": "changes to himself", ".jarvis_fixes.json": "fixes he made in his own code", ".jarvis_faults.json": "which errors came up in his code, and where in it",
    ".jarvis_chess.json": "the game on the board", ".jarvis_citations.json": "which style", ".jarvis_clips.json": "a setting", ".jarvis_gestures.json": "a setting",
    ".jarvis_doing.json": "what he is doing at this moment, until it is done", ".jarvis_morning.json": "which sign-ins worked, and when", ".jarvis_self_test.json": "which of his own features worked, by name",
    ".jarvis_guide.json": "which features were used, by name", ".jarvis_headsup.json": "settings, cached appointment times and which heads-ups were given",
    ".jarvis_health.json": "which trouble was mentioned", ".jarvis_lights.json": "how the lights were", ".jarvis_house_party.json": "the same, while there is a party", ".jarvis_presentmon.exe": "Intel's program that reads frame rates", ".jarvis_mapbox": "the key for the traffic",
    ".jarvis_voice_pending": "an empty marker for an unfinished voice message, with its temporary Ogg only during the approved WhatsApp upload",
    ".jarvis_microphone.json": "how loud the room is", ".jarvis_needs.json": "what was waved away today", ".jarvis_needle.json": "which playlist the record player starts", ".jarvis_project_messages.json": "whether to ask before a message",
    ".jarvis_reports.json": "reports opened on the public page", ".jarvis_shared.json": "the same things again, for the other computer: they go from it too",
    ".jarvis_guest.active": "an empty marker that guest mode has not been ended by the owner",
    ".jarvis_guest.new": "the guest mode switch and retry count during a save",
    ".jarvis_guest.json": "whether guest mode is on and when you can try the guard PIN again, never the PIN or the conversation",
    ".jarvis_station.txt": "the space station's path", ".jarvis_rewind.json": "whether your screen is kept for an hour", ".jarvis_screen_share.json": "that you are sharing your screen, and which windows to put back, until you stop", ".jarvis_subtitles.json": "where the subtitles go, and how large", ".jarvis_toddle_queries.json": "how the school's site is asked", ".jarvis_volumes.json": "volumes",
    ".jarvis_wake_volume.json": "a volume", ".jarvis_wallpaper.json": "whether he is the wallpaper, on which screens and on battery", ".jarvis_welcome_back.json": "a setting", ".jarvis_work.new": "on its way to the other computer",
    ".jarvis_lessons": "a lesson or call transcript until its notes are written, including while waiting for a retry", ".jarvis_storage.json": "in COMPUTER", ".jarvis_apps.json": "in COMPUTER", ".jarvis_playlists.json": "in COMPUTER",
}


# ---------- what leaves the computer ----------
@dataclass(frozen=True)
class Goes:
    to: str
    what: str
    when: str
    hosts: tuple[str, ...] = ()
    on: object = lambda b: True


def _has(path: str):
    return lambda b: bool(_at(b, path))


LEAVES = (
    Goes("ChatGPT (OpenAI)", "What you asked, the last few things we said, your notes, what I've picked up about you, what you changed in something I wrote, and what the question is about: an email, a chat, a note, a passage you ask me to rewrite in Word, a picture of your screen or pictures from a game clip you have me go through. On a longer job, the files it reads for it. For speaker notes, slide text, pictures to describe, selected supporting text and any rehearsal you ask me to use. For a wording suggestion on a Word comment, the marked words or your draft fix. For Excel, headings, up to four masked sample rows, row count and column sums. While I interpret, what you both say. When you ask me to mark a PDF by meaning, the text of the pages to search. For blacking out names or other categories, document text with obvious numbers and addresses removed, only after you agree.",
         "When a request needs a model, and a sum once a night in my self-test. When you ask me to check, the other model gets the question first, then both answers. With one plan I look up public questions on the web. It goes through your own ChatGPT account.", ("chatgpt.com",), lambda b: (b.cfg.raw.get("codex") or {}).get("enabled", True)),
    Goes("Claude (Anthropic)", "The same, when Claude is the one answering. Photos and sketches from your phone or iPad usually go here, with a past paper its mark scheme from your files, and what its camera sees while you have it open for me. For a job in the cloud: what you asked for, and the text of files you said yes to, which stay in that conversation until you delete it.", "When a request needs a model, or you want a job done in the cloud. It goes through your own Claude account.",
         ("claude.ai", "code.claude.com"), _has("services.claude")),
    Goes("Mailing lists", "A one-click request to the signed HTTPS address or an unsubscribe email from the account that received it.", "Only for the lists you approve.", (),
         lambda b: bool(_at(b, "inbox"))),
    Goes("Your printer", "The pages and settings you chose. The print queue can keep a copy. Microsoft Print to PDF saves a file in Downloads.", "When you ask to print a document.", on=_has("print_jobs")),
    Goes("Gmail in my Chrome", "Your searches and, after your yes, the email you heard read back.", "When you ask. I also check for unread mail for your briefing and alerts once set up.", ("mail.google.com",), _has("actions.mailboxes")),
    Goes("WhatsApp, Discord, Apple Messages, Outlook and Apple Mail", "Messages, emails and files you send, including your approved WhatsApp voice recordings, to the people you send them to.", "Once you've said yes, or at the time you set.", ("web.whatsapp.com", "outlook.office.com", "outlook.live.com", "discord.com"),
         lambda b: bool(_at(b, "actions.messages") or _at(b, "actions.outlook"))),
    Goes("Discord", "My voice in your call, from a bot of your own, and which voice channel you are in comes back. What is said to me there goes to ChatGPT or Claude for the answer, with nothing of yours beside it. I keep none of it.",
         "From when you have me join a call until I leave it.", ("discord.com", "gateway.discord.gg"), lambda b: bool(_at(b, "discord_call") and b.discord_call.key())),
    Goes("Toddle", "Your sign-in there, as if you opened it yourself, and a file you have me hand in.", "When you ask about school, every hour for new marks, and to warn you before something is due. A file only goes once you've said yes.", ("web.toddleapp.com",), _has("actions.toddle")),
    Goes("Your other computer", "What the page marks as shared, the last few things we said when you have me come over there, and the list of open work or copies you ask to move. It goes there through Syncthing, encrypted.", "While your memory is shared.", (), _has("shared.link")),
    Goes("Your own cloud drive", "Second copies of your IA drafts and of what you named. I put them in its folder on this computer, and OneDrive, iCloud, Google Drive or Dropbox uploads them to your account.", "Once you've said yes to it, and then after each change.", (),
         lambda b: ((_at(b, "backups.kept") or {}).get("place") or {}).get("kind") == "cloud"),
    Goes("Your phone", "What we say to each other there, through Tailscale. Alerts pass through Apple or Google, who can't read them.", "While a phone is connected.", ("login.tailscale.com",), _has("phone.phones")),
    Goes("Friends' Jarvises", "Only what you say yes to: a question, an answer, the hours or days you're free, a trick, a video you'd watch together, your part in a plan and what you propose to them. It goes through ntfy.sh, locked so that only that friend's Jarvis can read it. ntfy.sh sees your internet address, and that something went.",
         "Once you've said yes. The line to ntfy.sh stays open while a friend is connected.", ("ntfy.sh",), lambda b: bool(_at(b, "friend_talk") and (b.friend_talk.friends.all() or b.friend_talk.friends.invites))),
    Goes("A friend's computer", "A file you have me beam there, or theirs coming here, and while you watch a video together, where it is and whether it runs, never the video itself. On the walkie-talkie, what you say from the first tone to the second. It goes straight from one computer to the other, locked, so each of the two sees the other's internet address. iroh's relays, or your own, help the two find each other, and pass it on, still locked, where there's no straight way. They see both addresses and how much goes.",
         "Once you've said yes to that file, until all of it is there, to watching together, until one of you stops, or to the walkie-talkie, for a few minutes each time one of you talks. A friend you've allowed there can open the line whenever this computer is on.", ("use1-1.relay.n0.iroh.link", "usw1-1.relay.n0.iroh.link", "euc1-1.relay.n0.iroh.link", "aps1-1.relay.n0.iroh.link"), lambda b: bool(_at(b, "friend_beam.beams") or _at(b, "watch_together.room") or _at(b, "walkie.kept"))),
    Goes("Open-Meteo", "Where you want the weather for, as a town or a point on the map.", "For the weather, a few times an hour.", ("api.open-meteo.com", "geocoding-api.open-meteo.com"), _has("weather")),
    Goes("ipinfo.io or ipapi.co", "Your internet address, which tells them roughly where you are.", "When I start, because no city is set. Set yours and I stop asking them.", ("ipinfo.io", "ipapi.co"),
         lambda b: bool(b.weather) and not str((b.cfg.raw.get("hud") or {}).get("city") or "").strip()),
    Goes("OpenStreetMap and Mapbox", "Addresses you save, and where a drive starts and ends.", "When you ask when to leave.", ("nominatim.openstreetmap.org", "api.mapbox.com", "account.mapbox.com"), _has("leaving")),
    Goes("Google News and newspapers", "Topics your paper follows and countries you ask about.", "When you ask for your paper or the news. My self-test looks the same thing up for everybody once a night.", ("news.google.com", "feeds.bbci.co.uk", "www.jordannews.jo"),
         lambda b: bool(_at(b, "paper") or _at(b, "globe"))),
    Goes("Wikipedia, Openverse and YouTube", "What you want pictures or a video of, and which video a friend asks you to watch with them.", "When you ask to see something, when such a question comes, to learn what the video is really called, or for slides with pictures. My self-test looks the same thing up for everybody once a night.",
         ("en.wikipedia.org", "commons.wikimedia.org", "api.openverse.org", "www.youtube.com", "youtu.be", "www.youtube-nocookie.com"), _has("pictures")),
    Goes("The site of a video", "Which video it is, as when anyone opens its page. What is said in it then goes to the model with your question, and I forget it when I close.", "When you ask me something about a video. My self-test opens the same old one for everybody once a night.", (), _has("ask_video")),
    Goes("A web page you ask about", "Nothing goes to the site: I read the page from your browser. Its words then go to the model with your question, also if you're signed in there, and I forget them when I close.", "When you ask me something about the page in front of you.", (), _has("ask_page")),
    Goes("Cloudflare's list and the register of web names", "The name of a site, never the rest of the link. A short link's own service is asked where it leads, which it may count as a click. The site itself isn't opened. The words of the email, message or page go to the model, and a shop's name into Claude's web search.", "When you ask whether something is a scam.",
         ("security.cloudflare-dns.com", "cloudflare-dns.com", "rdap.org"), _has("scam_check")),
    Goes("LRCLIB", "The title and artist of the song that's on.", "When you ask for the lyrics. My self-test looks the same thing up for everybody once a night.", ("lrclib.net",), _has("stage.lyrics")),
    Goes("ESPN", "Just the date for a day's football fixtures.", "When you ask about a match, while I follow it for you, and once a night in my self-test.", ("site.api.espn.com",), _has("match")),
    Goes("Spotify", "Songs you ask for and playlists you want made. The app sends them, as when you press play.", "When you ask.", ("open.spotify.com", "www.spotify.com"), _has("actions")),
    Goes("GitHub", "Nothing about you when I look for a new version. A problem you report goes on a public page with the part of our conversation around it, private things taken out, after I've shown it to you and you've said yes.", "When you ask, and once a day at most to remind you of a new version. You can turn that off in my settings.",
         ("api.github.com", "github.com", "codeload.github.com"), lambda b: bool(_at(b, "actions.updates") or _at(b, "reports"))),
    Goes("Google and Microsoft", "A connection check with no request text. They see your internet address.", "Once a minute while online, more often during recovery or while requests are waiting, and when an answer takes more than a few seconds.", ("connectivitycheck.gstatic.com", "www.msftconnecttest.com"), lambda b: True),
    Goes("Cloudflare and Microsoft", "A test file, to see how fast your internet is.", "When you ask how your internet is, or to put the internet or the clock right.", ("speed.cloudflare.com", "www.msftconnecttest.com"), lambda b: bool(_at(b, "actions.health") or _at(b, "actions.repairs"))),
    Goes("NASA", "Nothing about you. I fetch the space station's path.", "When you ask about it, once a day at most.", ("nasa-public-data.s3.amazonaws.com",), _has("heavens")),
    Goes("adsb.lol, or adsb.fi when it doesn't answer", "A rounded-off point up to some 40 kilometres from you, to learn which planes are round there, and the flight numbers of those planes, to learn where they're going.",
         "When you ask about the planes above you, and every 15 seconds while they're on my screen. My self-test asks about London for everybody once a night.", ("api.adsb.lol", "vrs-standing-data.adsb.lol", "opendata.adsb.fi"), _has("planes")),
    Goes("Crossref, Open Library and public sources", "Source identifiers, titles, authors and public links. ChatGPT or Claude may look up a source or read a masked reference pattern. The essay and quotes stay here.",
         "When you ask for a reference check. Only reports and copies you request are saved, in workspace/Reference checks.", ("api.crossref.org", "openlibrary.org"), _has("check_references")),
    Goes("Web pages you point me at", "What any visit tells a site: your internet address.", "When you ask me to watch, cite or research a page, or to find something for less.", ("doi.org",), lambda b: bool(b.pages or b.citer or b.research or b.deals or b.legion)),
    Goes("Keyboard shortcut searches through ChatGPT or Claude", "The app name, operating system and action you asked about. The window title and screen contents stay here.",
         "When you ask for shortcuts I don't have on this computer and web lookup is on.", on=_has("app_shortcuts.look_up")),
    Goes("U²-Net model download", "A request for the background model. The photo stays on this computer.", "Only the first time, after you agree.",
         u2net.HOSTS, lambda b: u2net.configured() and bool(_at(b, "file_jobs") or _at(b, "scan"))),
    Goes("PresentMon download", "A request for Intel's program that reads frame rates. What it reads stays on this computer.", "Only the first time you have me measure a game.",
         u2net.HOSTS, _has("game_tuner.here")),
    Goes("Modrinth, Thunderstore and Fabric", "The name of the mod you want, the game or Minecraft version it's for, and what it needs. For a mod you downloaded yourself, a number worked out from the file, to see whether Modrinth knows it.", "When you ask me to add a mod to a game.",
         ("api.modrinth.com", "cdn.modrinth.com", "thunderstore.io", "ccdn.thunderstore.io", "gcdn.thunderstore.io", "meta.fabricmc.net"), _has("mods")),
    Goes("Steam's shop", "Which game you want to add a mod to, to see whether it has an anti-cheat.", "When you ask me to add a mod to a game from Steam.", ("store.steampowered.com",), _has("mods")),
    Goes("Microsoft's app list, the Microsoft Store and Homebrew", "Which app you want installed or updated, and nothing else about you. I fetch the whole list of apps to look through here, and ask the Store only for a name the list doesn't have, and what one of its apps is called when I set up a new computer. winget or Homebrew then fetches the app from its maker.",
         "When you ask me to install or update an app, or to remember or set up a computer.", ("cdn.winget.microsoft.com", "storeedgefd.dsx.mp.microsoft.com", "formulae.brew.sh"), _has("apps")),
    Goes("Mojang", "A request for Minecraft's server and its Java, and the Minecraft names of you and of friends who join, to check that they exist. Your own server asks it about everyone who joins, as every Minecraft server does.", "When you host a Minecraft server or join a friend's.",
         ("piston-meta.mojang.com", "piston-data.mojang.com", "api.minecraftservices.com", "www.minecraft.net"), _has("game_server")),
    Goes("Friends on a Minecraft server", "What Minecraft sends while you play. Your two computers connect directly where they can, so each can find out the other's internet address, else through relays of iroh (n0.computer), which can't read it but see both addresses and how much goes.", "While your Minecraft server is up and friends are invited, or you are on a friend's.",
         ("relay.n0.iroh.link",), lambda b: bool(_at(b, "game_server") and (b.game_server.guests or b.game_server.hosts))),
    Goes("PyPI", "A request for COLMAP, the program that scans with, or for iroh, which connects friends to a Minecraft server. Your pictures stay on this computer.",
         "Only the first time you scan something, or invite a friend to a Minecraft server or join one.", scan.HOSTS, lambda b: bool(_at(b, "scan") or _at(b, "game_server"))),
)
# Named in the code, and nothing goes there from him unasked.
OTHER_HOSTS = {
    **dict.fromkeys(("code.visualstudio.com", "help.obsidian.md", "obsidian.md", "helpx.adobe.com", "help.steampowered.com", "partner.steamgames.com",
                     "support.apple.com", "support.discord.com", "support.google.com", "support.mozilla.org", "support.spotify.com", "support.zoom.com",
                     "www.canva.com", "www.notion.com"), "sources for the built-in shortcut lists, which are read locally"),
    **dict.fromkeys(("schemas.microsoft.com", "schemas.openxmlformats.org", "www.w3.org"), "a name inside a file format"),
    **dict.fromkeys(("learn.microsoft.com", "support.microsoft.com", "openrgb.org", "example.com", "www.adsb.lol", "adsb.fi"), "mentioned, or opened in the browser as help"),
    **dict.fromkeys(("files.pythonhosted.org", "media.githubusercontent.com", "huggingface.co"), "where his voices and models are fetched from, once"),
    "registry.npmjs.org": "where a newer Codex for the longer jobs on ChatGPT is fetched from, only when there is none on the computer that will do",
    "libraries.minecraft.net": "where Minecraft's own launcher gets its parts, which he only checks a profile against",
    **dict.fromkeys(("classroom.google.com", "drive.google.com", "mail.google.com", "maps.google.com", "translate.google.com", "www.amazon.com", "www.facebook.com", "www.google.com", "www.instagram.com",
                     "www.linkedin.com", "www.netflix.com", "www.reddit.com", "www.tiktok.com", "www.twitch.tv", "www.wikipedia.org", "x.com"), "opened in the user's browser, when they say so"),
}
STAYS = ("The last reason goes when I close or you clear the conversation. No name, request or file goes with it.",
         "Word comments and replies. I keep no review log. Tracked fixes stay in Word or in a reviewed copy beside your file.",
         "Letter templates, lists and previews stay here. Only the Word copies and optional PDFs you approve are saved beside the letter.",
         "Sound from the microphone. It becomes words on this computer, and I don't keep or send the sound.",
         "Your voiceprint, your habits, where your time went and what you had open, unless you talk to me about them. When you half remember a site or a file and its name doesn't match, a model sees the names of what you had open, no addresses.",
         "The photos, searches and index used to find things in Pictures. Only the initial model download needs the internet.",
         "PDF marks stay in a copy beside the original. I keep file identifiers with what I did and the previous version in memory for undo.",
         "The debug log. A model only sees old conversations if you ask me about them.")


# ---------- asking for it ----------
_LEAD = r"(?:(?:so|and|ok|okay|please|can you|could you|jarvis|just) )*"
_ME = r"(?:about|on|of) me"
_PAGE = re.compile(
    rf"{_LEAD}(?:(?:show me|open|bring up|pull up|let me see|list) (?:the page (?:of|with|about) )?(?:everything|all|what|whatever)(?: that)? you(?:'ve| have)? (?:know|kept?|stored?|saved?|remember|got|have|hold|learn(?:ed|t))(?: {_ME})|"
    r"(?:show me|open|bring up) (?:all )?my (?:data|personal data|information)(?: page)?|"
    rf"(?:what|which)(?: kind of| sort of)?(?: personal)? (?:data|info|information) (?:do|have) you (?:keep|kept|have|got|store|stored|save|saved|hold|collect|collected)(?: {_ME})?|"
    rf"what (?:all )?do you (?:keep|store|save|collect|hold|record) {_ME})(?: please| exactly)?")
_OUT = re.compile(
    rf"{_LEAD}(?:what|which of my (?:data|information))(?: data| information)? (?:leaves|goes out of|is sent from|gets sent from) (?:my|this|the) (?:computer|pc|mac|laptop)|"
    rf"{_LEAD}(?:what|which)(?: data| information)? (?:do|are) you (?:send|sending|share|sharing) (?:about me )?(?:to|with) (?:chat ?gpt|openai|claude|anthropic|(?:the )?(?:internet|cloud)|other people|anyone|companies|others)(?: about me)?|"
    rf"{_LEAD}who (?:do you (?:send|share|give) my (?:data|information|stuff) (?:to|with)|(?:sees|gets|can see|has) my (?:data|information))|"
    rf"{_LEAD}(?:is|does) my (?:data|information) (?:private|safe|leave (?:my|this) (?:computer|pc|mac|laptop))(?: with you)?")
_AWAY = re.compile(rf"{_LEAD}(?:close|hide|put away|get rid of)(?: (?:it|that|this|the page|that page|this page|my data))?|{_LEAD}(?:go back|clear the screen|i'm done|that's all)")


class Known:
    def __init__(self, brain, user: str = "sir"):
        self.brain, self.user = brain, user
        self.show = None   # show(do, about): puts the page up or away on the display. None without one
        self.up = False    # the page is on the display
        self._lock = threading.Lock()

    # ---------- by voice ----------
    def handle(self, text: str) -> str | None:
        t = normalize(after_preface(text))
        away = bool(self.brain.away_speaker)
        if self.up and self.show and not away and _AWAY.fullmatch(t):
            self.close()
            return f"Very good, {self.user}."
        out = bool(_OUT.fullmatch(t))
        if not out and not _PAGE.fullmatch(t):
            return None
        if out:
            told = self._told_out()
        else:
            kept = [k["title"] for k in self.kinds() if k["there"]]
            told = f"I keep {len(kept)} kinds of things about you, {self.user}, all on {'your computers' if self._other() else 'this computer'}."
        if self.show is None:
            return f"{told} With my display on, I can show you all of it, and you can delete any."
        if away:
            return f"{told} The whole list is on my screen at the computer: ask me there and you can delete any of it."
        self.up = True
        self.show("open", "leaves" if out else "")
        return f"{told} {'It is all on the screen.' if out else 'Here they are. You can delete any of it.'}"

    def _told_out(self) -> str:
        models = [g.to.partition(" (")[0] for g in LEAVES[:2] if self._on(g)]
        to = " or ".join(models)
        first = f"What you ask goes to {to}, {self.user}, with your notes and what I know about you, whenever a request needs a model." if to else f"No model is set up, {self.user}, so nothing you say goes to one."
        return f"{first} The sound of your voice stays on this computer unless you ask me to share it, as with a WhatsApp recording."

    def close(self):
        self.up = False
        if self.show:
            self.show("close", "")

    # ---------- the page ----------
    def from_page(self, sent: dict) -> tuple[dict, int]:
        """What the page sent: {do: "opened"/"closed"}, {kind, ids}, {kind, all: true} or {everything: "delete"}. (the answer, its HTTP status)."""
        ids, kind = sent.get("ids"), sent.get("kind")
        if set(sent) == {"do"} and sent["do"] in ("opened", "closed"):
            self.up = sent["do"] == "opened"
            return {"ok": True}, 200
        if set(sent) == {"everything"} and sent["everything"] == "delete":
            return self.delete_everything(), 200
        if set(sent) == {"kind", "all"} and kind in BY_KEY and sent["all"] is True:
            return self.delete(kind), 200
        if set(sent) == {"kind", "ids"} and kind in BY_KEY and isinstance(ids, list) and ids and all(isinstance(i, str) for i in ids):
            return self.delete(kind, ids), 200
        return {"ok": False}, 400

    def _it(self, k: Kind):
        """What holds this kind, or None if that part of him is off."""
        it = _at(self.brain, k.it) if k.it else self.brain
        needs = {"facts": "memory", "notes": "notes", "projects": "room", "ias": "ias"}.get(k.key)
        return None if needs and not getattr(self.brain, needs, None) else it

    def _files(self, k: Kind) -> list[Path]:
        return [*(_workspace(self.brain) / f for f in k.files), *(map(Path, k.at(self.brain)) if k.at else ())]

    def _other(self) -> str:
        """What the user's other computer is called, if the two share their memory."""
        shared = self.brain.shared
        return (shared.link or {}).get("name", "") if shared else ""

    def _summary(self, k: Kind) -> dict:
        d = {"key": k.key, "group": k.group, "title": k.title, "what": k.what, "note": k.note, "ask": k.ask, "list": k.rows is not None, "each": k.drop is not None, "unit": k.unit, "count": None,
             "there": False, "shared": bool(k.part and self._other()), "trouble": False, "off": False}
        try:
            it = self._it(k)
            if it is None:  # switched off: what it kept before may still be there
                d["off"] = True
                files = self._files(k) if k.key in ("last_place", "signature") else [_workspace(self.brain) / f for f in k.files]
                d["there"] = any(f.exists() for f in files)
                d["list"] = d["each"] = False
                return d
            n = k.count(it) if k.count else len(k.rows(it)) if k.rows else None
            d["count"] = n if k.rows else None
            d["there"] = bool(n) if n is not None else any(f.exists() and (f.is_file() or any(f.iterdir())) for f in self._files(k))
        except Exception as e:  # said on the page: an empty list would look as if there were nothing
            print(f"(what I know about you: {k.key} couldn't be read: {e.__class__.__name__})")
            d["trouble"] = d["there"] = True
        return d

    def kinds(self) -> list[dict]:
        return [self._summary(k) for k in KINDS]

    @staticmethod
    def _safely(goes: Goes, b) -> bool:
        try:
            return bool(goes.on(b))
        except Exception:
            return True  # better one too many than one that isn't told

    def _on(self, goes: Goes) -> bool:
        return self._safely(goes, self.brain)

    def page(self) -> dict:
        return {"groups": [{"key": k, "title": t} for k, t in GROUPS], "kinds": self.kinds(), "other": self._other(), "folder": str(_workspace(self.brain).parent),
                "leaves": [{"to": g.to, "what": g.what, "when": g.when} for g in LEAVES if self._on(g)], "stays": list(STAYS)}

    def rows(self, key: str) -> dict | None:
        k = BY_KEY.get(key)
        if not k or not k.rows:
            return None
        try:
            it = self._it(k)
            rows = k.rows(it) if it is not None else []
        except Exception as e:
            print(f"(what I know about you: {key} couldn't be read: {e.__class__.__name__})")
            return {"rows": [], "more": 0, "trouble": True}
        return {"rows": rows[:MOST], "more": max(0, len(rows) - MOST), "trouble": False}

    # ---------- deleting ----------
    def delete(self, key: str, ids=None) -> dict:
        """Some of one kind, or (ids None) all of it. {"ok", "said", "kind": how that kind is now}."""
        k = BY_KEY.get(key)
        if not k or ids is not None and not k.drop:
            return {"ok": False, "said": "There's no such thing to delete."}
        with self._lock:
            trouble = self._delete(k, None if ids is None else set(ids))
        return {"ok": not trouble, "said": trouble or "Deleted.", "kind": self._summary(k)}

    def _delete(self, k: Kind, ids: set | None) -> str:
        """Why it couldn't be deleted, or ""."""
        cannot = "I couldn't delete that. It's still there."
        try:
            it = self._it(k)
            if it is None:  # nothing holds it, so the file is all there is
                if k.key in ("last_place", "signature"):
                    for file in self._files(k):
                        file.unlink(missing_ok=True)
                    return ""
                for f in k.files:
                    file = _workspace(self.brain) / f
                    shutil.rmtree(file) if file.is_dir() else file.unlink(missing_ok=True)
                return ""
            before = {f: self._stamp(f) for f in self._files(k)}
            before = {f: s for f, s in before.items() if s}
            had = bool(k.rows(it)) if k.rows else True
            if ids is not None:
                k.drop(it, ids)
            elif k.wipe:
                k.wipe(it)
            else:
                k.drop(it, {r["id"] for r in k.rows(it)})
            self._pass_on(k)
            left = {r["id"] for r in k.rows(it)} if k.rows else set()
            if left & ids if ids is not None else left:
                return cannot
            if had and before and all(self._stamp(f) == s for f, s in before.items()) and k.key != "copied":
                return "It's gone for now, but I couldn't change the file it is kept in, so it may come back. Check that the disk isn't full."
            return ""
        except CannotDelete as e:
            self._pass_on(k)
            return str(e)
        except Exception as e:
            print(f"(what I know about you: {k.key} couldn't be deleted: {e.__class__.__name__}: {e})")
            return cannot

    @staticmethod
    def _stamp(f: Path):
        try:
            s = f.stat()
            return s.st_mtime_ns, s.st_size, s.st_ino
        except OSError:
            return None

    def _pass_on(self, k: Kind):
        if k.part and self.brain.shared:
            self.brain.shared.forgot(k.part)

    def delete_everything(self) -> dict:
        """All of it but the ways in, which are signed out of one by one."""
        trouble = []
        with self._lock:
            for k in KINDS:
                if k.every and self._delete(k, None):
                    trouble.append(k.title)
        said = f"Deleted, except: {', '.join(trouble)}. Try those again." if trouble else "Deleted. What is left is where you're signed in."
        return {"ok": not trouble, "said": said}


def make_known(cfg, brain) -> Known:
    return Known(brain, str(cfg.raw.get("user_name", "sir")))
