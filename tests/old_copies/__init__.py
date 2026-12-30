"""Frozen inputs, independent of git and of the new writers. See README.md in this directory."""
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

import numpy as np
import yaml

from jarvis.release import number

HERE = Path(__file__).parent
VERSIONS = json.loads((HERE / "versions.json").read_text(encoding="utf-8"))
DEFAULTS = json.loads((HERE / "defaults.json").read_text(encoding="utf-8"))
NOW = datetime(2032, 7, 12, 15)
PAGE, BUTTON, PLACE = "made-up phone", "made-up button", "made-up place"


def inventory(version):
    folders, counts = set(), {}
    for tag, delta in VERSIONS.items():
        folders.update(delta["folders"])
        counts.update(delta["counts"])
        if tag == version:
            return folders, counts
    raise KeyError(version)


def state(version):
    """Expand the deltas from the release commits, never borrow defaults from the current copy."""
    names, settings = set(), {}
    for number, delta in VERSIONS.items():
        names.update(delta["workspace"])
        for key in delta["removed"]:
            del settings[key]
        settings.update(DEFAULTS[number])
        if version == number:
            return names, settings
    raise KeyError(version)


def nested(settings):
    tree = {}
    for key, value in settings.items():
        *sections, leaf = key.split(".")
        parent = tree
        for section in sections:
            parent = parent.setdefault(section, {})
        parent[leaf] = value
    return tree


def _mark(key):
    return hashlib.sha256(key.encode()).hexdigest()


def workspace(version, folder):
    from gadget_samples import GRADES
    from palace_sample import ENZYMES
    from jarvis.workshop_library import READY

    data = json.loads((HERE / "workspace.json").read_text(encoding="utf-8").replace("@ROOT@", folder.as_posix()))
    # Reuse large sample payloads. Keep their old envelopes here.
    tool = data["gadgets"]["tools"]["g1"]
    data["gadgets"]["tools"]["g1"] = {**GRADES, **tool, "parts": GRADES}
    data["palaces"]["palaces"]["m1"]["rooms"] = ENZYMES["rooms"]
    data["designs"]["designs"]["d1"]["versions"][0]["design"] = READY[0]["design"]
    data["reminders"].append(dict(due="2032-07-13T19:00:00", kind="trip", what="pack for zqtrips"))
    for item in data["later"]:
        item.update(subject="", mail={}, home="", mine=True, asked=0, asked_at="", tried="")
    for fact in data["memory"]["facts"]:
        fact.update(until="", item=0)
    data["doing"]["at"] = time.time()
    phone = data["phone"]
    device = {"name": "iPhone", "since": "2032-07-11"}
    phone["phones"] = [dict(device, key=_mark(BUTTON), button=_mark(PAGE)), dict(device, key=_mark(PAGE))]
    if number(version) >= (1, 0, 2):
        for job in data["repeats"]:
            job["theirs"] = ""
    if number(version) >= (1, 1, 0):
        phone["alerts"].update(on=True, first="pad", off=["phone"])
    if number(version) >= (1, 1, 1):
        for key in ("car", "watch"):
            phone["phones"].append(dict(device, key=_mark(key), button=_mark(PAGE), **{key: True}))
    if number(version) >= (1, 4, 1):
        phone["phones"].append(dict(device, key=_mark("share"), button=_mark(PAGE), share=True))
        data["reminders"].append(dict(due="school", kind="place", what="zqreminders bag"))
        phone["phones"].append(dict(device, key=_mark(PLACE), button=_mark(PAGE), place=True))
    return data


INDEX = """
CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT);
CREATE TABLE files (id INTEGER PRIMARY KEY, path TEXT UNIQUE, size INTEGER, changed REAL, vault TEXT, title TEXT, kind TEXT);
CREATE TABLE spans (id INTEGER PRIMARY KEY, file INTEGER, print TEXT);
CREATE INDEX by_file ON spans(file);
CREATE INDEX by_print ON spans(print);
CREATE VIRTUAL TABLE words USING fts5(title, place, body, tokenize='porter unicode61 remove_diacritics 2');
CREATE TABLE links (file INTEGER PRIMARY KEY, names TEXT);
INSERT INTO about VALUES ('made for', '(1, [], '''')');
INSERT INTO files VALUES (1,'science.md',15,1,'School','Mars','md');
INSERT INTO spans VALUES (1,1,'sample');
INSERT INTO words VALUES ('Mars','School','The red planet');
"""
DATABASES = {
    "vaults.db": INDEX, "documents.db": INDEX,
    "newsletters.sqlite": "CREATE TABLE receipts (id TEXT PRIMARY KEY, state TEXT NOT NULL, stamp REAL NOT NULL);"
                          "INSERT INTO receipts VALUES ('zqnewsletters','claimed',1973237400);",
    "screenshots.sqlite3": """CREATE TABLE settings (key TEXT PRIMARY KEY, value REAL);
        CREATE TABLE shots (ticket TEXT PRIMARY KEY, path TEXT UNIQUE, name TEXT, at REAL, text TEXT, identity TEXT);
        CREATE TABLE restored (identity TEXT PRIMARY KEY);
        CREATE TABLE left_out (identity TEXT PRIMARY KEY);
        INSERT INTO shots VALUES ('one','bus.png','zqscreenshots bus.png',1973237400,'Timetable','x');""",
    "photos/photos.sqlite3": "CREATE TABLE library (id TEXT PRIMARY KEY, vector BLOB);",
    "photo_review/review.sqlite3": "CREATE TABLE measurements (id TEXT PRIMARY KEY, features TEXT, pattern BLOB);",
}
OTHER = {
    "briefed": "2032-07-12", "station.txt": "ISS (ZARYA)\n", "mapbox": "fake-token", "documents_allowed": "yes",
    "lessons/class.txt": "Class on motion", "guard_photos/aaaaaaaaaaaaaaaa.jpg": "photo stand-in",
    "scans/one/mesh.obj": "v 0 0 0\n", "text_attempts/example": "", "voice_pending": "",
    "presentmon.exe": "inert stand-in", "work.new": "{}",
}


def beside(folder, version):
    """Setup, bookmarks, delivery receipts, logs, and the Downloads and older-version journals."""
    w = folder / "workspace"
    # The contents here belong to the user or to another program. They must not be parsed or replaced.
    for name in inventory(version)[0]:
        (w / name).mkdir()
        if name in ("chrome", "pages-chrome", "window"):
            (w / name / "Default").mkdir()
            (w / name / "Default/Preferences").write_text('{"profile":{"name":"Fera"}}', encoding="utf-8")
        else:
            (w / name / "Field notes.txt").write_text("Café", encoding="utf-8")
    (folder / "vaults").mkdir()
    (folder / "vaults/science.md").write_text("# Mars\nThe red planet", encoding="utf-8")
    (folder / "voices").mkdir()
    (folder / "voices/voice.onnx").write_bytes(b"inert voice stand-in")
    window = dict(url="http://127.0.0.1:1/", at=1973237400., fullscreen=False)
    if number(version) >= (1, 5, 0):
        window["app_key"] = "fake key"
    (w / "app_window.json").write_text(json.dumps(window), encoding="utf-8")
    if number(version) >= (1, 4, 1):
        (folder / "voices/.signature.png").write_bytes(b"inert signature stand-in")
    answers = dict(name="Fera", called="Fera", country="962", level="University", typed=True, vaults=[], minds=["chatgpt"],
                   extras={"whatsapp": True, "discord": False, "email": True, "spotify": True, "toddle": False})
    setup = dict(answers=answers, done="2032-07-11T12:00:00", left=None, installed=["codex"])
    (w / "setup.json").write_text(json.dumps(setup), encoding="utf-8")
    (folder / "project_links.yaml").write_text("Class: session_example\n", encoding="utf-8")
    (folder / "logs").mkdir()
    line = dict(ts="2032-07-12T12:00:00", session="s", event="exchange", text="What is twelve plus six?", reply="18")
    (folder / "logs/jarvis-2032-07-12.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
    book = dict(title="Field notes", key="field", kind="text", at=1, when=1973237400., done=False)
    key = hashlib.sha1(b"field").hexdigest()[:16]
    lines = [[s, i, "", False] for i, s in enumerate(("Chapter one", "Chapter two"))]
    if number(version) >= (1, 1, 0):
        lines = [line + ["", 0.] for line in lines]
    (w / "reading").mkdir()
    (w / "reading/places.json").write_text(json.dumps(dict(pace=1.1, books={key: book})), encoding="utf-8")
    (w / "reading" / f"{key}.json").write_text(json.dumps(lines), encoding="utf-8")
    for queue in (["later", "errands"] if number(version) >= (1, 0, 2) else ["later"]):
        marks = w / f".jarvis_{queue}_sent"
        marks.mkdir()
        (marks / "already").write_text("sent", encoding="utf-8")
    with closing(sqlite3.connect(w / ".jarvis_deeds.downloads.sqlite3")) as db:
        db.execute("CREATE TABLE tidy (ticket TEXT PRIMARY KEY, started TEXT, data TEXT)")
        db.execute("INSERT INTO tidy VALUES ('old','2001-01-01',?)", (json.dumps(dict(called="Downloads", files=[], made=[])),))
        db.commit()
    if number(version) >= (1, 0, 3):
        root = w / "versions"
        (root / "objects").mkdir(parents=True)
        data = b"Earlier draft"
        digest = hashlib.sha256(data).hexdigest()
        (root / "objects" / digest).write_bytes(data)
        with closing(sqlite3.connect(root / "index.sqlite3")) as db:
            db.executescript((HERE / "versions.sql").read_text(encoding="utf-8"))
            db.execute("INSERT INTO items VALUES ('draft', ?, NULL, '', 1, NULL)", (str(folder / "Essay.md"),))
            db.execute("INSERT INTO copies VALUES (1,'draft',1973237400,?,?)", (digest, len(data)))
            db.commit()


def write(folder, version):
    """A complete old installation. No real host, secrets, accounts, model or audio."""
    w = folder / "workspace"
    w.mkdir()
    names, defaults = state(version)
    data = workspace(version, folder)
    for name in names:
        if name.endswith(".json"):
            (w / (".jarvis_" + name)).write_text(json.dumps(data[name[:-5]]), encoding="utf-8")
    for name, body in {**OTHER, **DATABASES}.items():
        if name.split("/")[0] not in names:
            continue
        path = w / (".jarvis_" + name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if name in DATABASES:
            with closing(sqlite3.connect(path)) as db:
                db.executescript(body)
        else:
            path.write_text(body, encoding="utf-8")
    if "recorded_voice.npz" in names:
        np.savez(w / ".jarvis_recorded_voice.npz", row=np.zeros(1024, dtype=np.float32), gain=1., made=1973237400.)
    assert {p.name[8:] for p in w.iterdir()} == names
    beside(folder, version)

    (folder / ".release").mkdir()
    (folder / ".release/config.yaml").write_text(yaml.safe_dump(nested(defaults), sort_keys=False), encoding="utf-8")
    shipped = {"config.yaml": hashlib.sha256((folder / ".release/config.yaml").read_bytes()).hexdigest()}
    (folder / "release.json").write_text(json.dumps(dict(version=version, repository="sample/jarvis", files=shipped)), encoding="utf-8")
    edits = {"user_name": "Fera", "voice.speech_speed": 1.32, "messages.country_code": 962, "phone.alert_text": False,
             "voice.input_mode": "text", "actions.screen.max_steps": 11, "routes.pc.prefer": "chatgpt"}
    if "gta.enabled" in defaults:
        edits.update({"gta.enabled": False, "gta.playlist": "Dusk"})
    if "phone.remote" in defaults:
        edits["phone.remote"] = False
    own = {"codex.enabled": True, "claude.enabled": False, "messages.discord": False, "known_as": "Nova", "user_real_name": "Fera", "guide.tips": False, "memory.learn": False,
           "routes.pc.sandbox": "read-only", "projects.confirm": True, "voice.wakeword_threshold": 0.64}
    (folder / "config.yaml").write_text(yaml.safe_dump(nested({**defaults, **edits}), sort_keys=False), encoding="utf-8")
    (folder / "settings.yaml").write_text(yaml.safe_dump(nested(own)), encoding="utf-8")
    (folder / "notes.md").write_text("# People\n\n- Nilo Vale, my cousin\n\n# About me\nI sign my emails as Fera Vale.\n", encoding="utf-8")
    (folder / "contacts.md").write_text("# People\n- Nilo Vale: 079 555 1234, discord nilovale\n", encoding="utf-8")
    (folder / "own").mkdir()
    (folder / "own/My notes.txt").write_text("My notes\n\n[2032-07-12 12:00:00]\nCafé\nline two\n\n[2032-07-12 12:00:00]\n梨\n", encoding="utf-8")
    steps = [dict(tool="open", target="Calculator")]
    if version == "1.0.0":
        steps.append(dict(tool="gta", target="VI", text="none"))
    routine = dict(name="zqroutines", triggers=["evening break"], steps=steps, taught=True, kind="open")
    (folder / "pipelines.json").write_text(json.dumps(dict(pipelines=[routine], watching={})), encoding="utf-8")
    return {**own, **edits}
