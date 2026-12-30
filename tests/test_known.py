"""The page of what he knows about the user (jarvis/known.py): all of it is on there, and what is deleted is gone for good. Made-up data only."""
import http.client
import json
import re
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from gadget_samples import GRADES
from test_dream import GLASS
from palace_sample import ENZYMES

from jarvis import known
from jarvis.workshop_library import READY
from jarvis.known import BY_KEY, KINDS, LEAVES, OTHER_HOSTS, PLAIN, Known

CODE = Path(known.__file__).parent
SOURCE = {p: p.read_text(encoding="utf-8") for p in CODE.rglob("*.py")}


@pytest.fixture
def brain(tmp_path, monkeypatch):
    import together

    b = together.everything(tmp_path, monkeypatch)[0]
    b.cfg.codex["workspace"] = str(tmp_path / "workspace")
    (tmp_path / "workspace").mkdir(exist_ok=True)
    b.known.up = False
    return b


def kinds(b):
    return {k["key"]: k for k in b.known.kinds()}


# ---------- nothing is left out ----------
def test_every_file_he_keeps_is_on_the_page():
    told = {f for k in KINDS for f in k.files} | set(PLAIN)
    named = {n.rstrip(".") for p, text in SOURCE.items() if p.name != "known.py" for n in re.findall(r"""["'/\\](\.jarvis_[\w.]+)""", text)}
    named = {n for n in named if not n.endswith(("_", ".bad", ".tmp", ".part"))}
    assert not named - told, "say in jarvis/known.py what these are: in KINDS if they say something about the user, else in PLAIN"


def test_every_address_he_uses_is_on_the_page():
    told = {h for g in LEAVES for h in g.hosts} | set(OTHER_HOSTS)
    named = {h.lower() for p, text in SOURCE.items() if p.name != "known.py" for h in re.findall(r"https?://([\w-]+(?:\.[\w-]+)*\.[a-z]{2,})\b", text)}
    assert not named - told, "say in jarvis/known.py what goes there, in LEAVES, or in OTHER_HOSTS why nothing does"


def test_every_kind_can_be_read_and_deleted(his):
    for k in kinds(his[0]).values():
        assert not k["trouble"], k["key"]
    for k in KINDS:
        assert k.wipe or k.drop, k.key
        assert k.title and k.what and k.group in dict(known.GROUPS)


# ---------- really kept, and really gone: every store with its own file ----------
def full(folder: Path, monkeypatch):
    """Everything he can keep, in its real files, with a word in each that is found nowhere else: "zq" and the kind."""
    from jarvis.own_monitor import OwnMonitor

    monkeypatch.setattr("jarvis.own_chrome.OwnChrome._start", no_browser)
    monkeypatch.setenv("HOME", str(folder / "home"))
    monkeypatch.setenv("USERPROFILE", str(folder / "home"))
    w, now = folder / "workspace", datetime.now().replace(microsecond=0)
    w.mkdir()
    monkeypatch.setattr("jarvis.own_monitor.make_own_monitor", lambda cfg, workspaces, pc:
                        OwnMonitor(types.SimpleNamespace(screens=lambda: []), pc, file=w / ".jarvis_own_monitor.json"))
    then, soon, secs = (now - timedelta(hours=3)).isoformat(), (now + timedelta(days=2)).isoformat(), now.timestamp() - 9000
    day = (now - timedelta(hours=5)).date().isoformat()
    from jarvis.reusable_texts import key
    kept = {
        "phone_buttons": {"buttons": [{"id": c * 32, "label": "zqphone_buttons " + c, "text": "Open " + c} for c in "ab"]},
        "last_place": {"word": "school", "at": secs, "marker": "zqlast_place"},
        "shortcuts": {str(n): f"zqshortcuts {n}" for n in (1, 2)},
        "reusable_texts": {key(n): dict(name=n, parts=[dict(text="Hello", bold=False, link="")]) for n in ("zqreusable_texts", "Second text")},
        "pacing": {"goals": {"Claude": {"until": soon[:10]}}, "costs": {"Claude/zqpacing/weekly_all": [3.5]}},
        "essay": {"font": "zqessay", "spacing": 2, "header": True},
        "walk": {"at": 0, "serves": 2, "units": {}, "paused": False, "due": {}, "day": now.date().isoformat(),
                 "plan": {"unsafe": "", "title": "zqwalk", "minutes": 4, "serves": 2, "needed": [{"name": "oats", "amount": 50, "unit": "g", "tool": False}],
                          "steps": [{"number": 1, "say": "Toast {1}.", "show": "", "warning": "", "minutes": 0, "timer": "", "picture": "", "heat": ""}],
                          "sources": [{"title": "Kitchen", "url": "https://example.com/oats"}]}},
        "partner": {"es": {"step": 3, "first": 3, "turns": 5, "seconds": 90, "at": then, "words": [{"word": "la cuenta", "means": "the zqspeaking_partner bill"}], "slips": [{"topic": "gender", "said": "el mesa", "right": "la mesa", "count": 1}]},
                    "fr": {"step": 2, "first": 2, "turns": 5, "seconds": 90, "at": then, "words": [], "slips": [{"topic": "zqspeaking_partner", "said": "le table", "right": "la table", "count": 1}]}},
        "mind_maps": {"maps": [{"key": f"m{n}", "title": f"zqmind_maps {n}", "at": then, "named": True, "nodes": {"root": {"t": f"zqmind_maps {n}", "u": "", "s": "", "c": 0}, "a1": {"t": "Clamp", "u": "root", "s": "right", "c": 0}}} for n in (1, 2)]},
        "talks": [{"at": then, "kind": "speech", "topic": "zqpresenting", "minutes": 3, "seconds": 170, "words": 400, "umms": 6}, {"at": now.isoformat(), "kind": "talk", "topic": "zqpresenting two", "minutes": None, "seconds": 90, "words": 200, "umms": None}],
        "memory": {"facts": [{"text": "I play zqfacts on Sundays", "at": secs}, {"text": "My cat is called zqfacts Biscuit", "at": secs}], "waiting": []},
        "corrections": {"corrections": [{"id": "k1", "will": "I'll leave out zqcorrections.", "said": "stop showing me zqcorrections", "at": secs}, {"id": "k2", "will": "I'll say zqcorrections two.", "said": "always say zqcorrections two", "at": secs + 1}]},
        "taste": {"tastes": [{"id": "z1", "text": "Leave out zqtaste", "kind": "email", "at": secs}, {"id": "z2", "text": "Say zqtaste two", "kind": "message", "at": secs + 1}], "waiting": [], "files": [], "paused": False, "calls": ["", 0]},
        "room_ears": {"listens_for": ["bell"], "names": ["zqroom_ears", "zqroom_ears two"], "bell": [], "not_bell": []},
        "leaving": {"places": {"home": {"label": "12 zqplaces Street", "lat": 31.9, "lon": 35.9}, "school": {"label": "zqplaces School", "lat": 31.8, "lon": 35.8}}},
        "heard_names": {"zqheard": "Omar"}, "right_names": {"whatsapp zqwhich": {"way": "whatsapp", "said": "zqwhich", "name": "zqwhich Haddad", "ids": ["zqwhich haddad"], "among": ["*"]}}, "heard_as": {"zqheard two": "Spotify"},
        "habits": {"things": {"open|zqhabits": {"kind": "open", "name": "zqhabits", "at": [then]}, "open|zqhabits b": {"kind": "open", "name": "zqhabits b", "at": [then, now.isoformat()]}}},
        "my_day": {"off": False, "since": secs, "days": {day: {"app:zqtime": 3600.0, "app:Word": 120.0}}},
        "open": {"off": False, "sessions": [{"start": secs, "end": secs + 600, "boot": 0, "worked": 600, "things": [{"kind": "app", "name": "zqopen essay", "target": "x"}]}]},
        "heard_words": {"words": {"zqmisheard": "Toddle"}, "sentences": {"open zqmisheard two": "Open Steam"}},
        "game_server": {"eula": then, "version": "26.4.1", "me": {"name": "zqgame_server", "uuid": "ab" * 16}, "guests": [], "hosts": [{"who": "fone", "id": "cd" * 8, "v": "26.4.1", "state": "in", "secret": "ef" * 32, "name": "zqgame_server", "n": 1, "m": 1, "tell": "", "open": None, "yes": ""}]},
        "game_tuner": {"games": [{"id": str(n), "game": f"zqtuned_games {n}", "exe": "", "at": then, "state": "done", "changes": [], "before": None, "after": None} for n in (1, 2)]},
        "mods": {"mods": [{"id": str(n), "game": "zqgame", "key": "k", "kind": "bepinex", "root": "", "mod": f"zq{n}", "name": f"zqmods {n}", "version": "1.0.0", "at": then, "needed": False, "needs": [], "loader": False, "files": [], "dirs": []} for n in (1, 2)], "saves": []},
        "move": {"day": now.date().isoformat(), "plan": {"items": [{"title": "zqmove"}]}},
        "tab_lists": [{"id": str(n), "at": then, "pages": [{"title": f"zqtab_lists {n}", "url": f"https://example.com/{n}", "group": "School"}]} for n in (1, 2)],
        "pc_changes": {"first": then, "at": then, "last": {}, "changes": [{"kind": "program", "what": "added", "name": f"zqpc_changes {n}", "at": then, "key": str(n)} for n in (1, 2)]},
        "had_open": {"since": secs - 90000, "things": [{"kind": "page", "key": f"https://a.example/{n}", "name": f"zqhad_open {n}", "title": f"zqhad_open {n}", "app": "Chrome", "site": "a.example", "exe": "chrome.exe", "secs": 60,
                                                        "seen": [[secs - 80000 + n, secs - 80000 + n]]} for n in (1, 2)]},
        "diary": {"me": "aa", "off": False, "calls": ["", 0], "done": {}, "kept": {f"{day}|aa": {"lines": ["You saw zqdiary."], "at": then}, "2020-01-02|aa": {"lines": ["You saw zqdiary two."], "at": then}}},
        "week": {"since": then, "games": [{"game": "zqweek", "start": then, "seconds": 900}], "handed": [{"at": then, "title": "zqweek lab"}], "waiting": {}, "set": {}},
        "study": {"current": None, "log": [{"start": then, "seconds": 1500, "subject": "zqstudy"}]},
        "deeds": [{"at": then, "did": "added zqdeeds to your calendar", "group": "a"}, {"at": now.isoformat(), "did": "made zqdeeds two", "group": "b"}],
        "dictations": [{"at": then, "text": "zqdictations one", "into": "Word"}, {"at": now.isoformat(), "text": "zqdictations two", "into": "Word"}],
        "reminders": [{"due": soon, "kind": "reminder", "what": "ring zqreminders"}, {"due": soon, "kind": "alarm", "what": ""}],
        "one_jobs": [{"id": "o1", "what": "build my zqone_jobs vault", "due": soon, "made": then, "how": "plain"}, {"id": "o2", "what": "compare zqone_jobs two", "due": soon, "made": then, "how": "plain"}],
        "reactions": {"rules": [{"id": "r1", "kind": "whatsapp", "who": "Omar", "do": "open zqreactions", "made": then}, {"id": "r2", "kind": "back", "do": "open zqreactions two", "made": then}], "news": []},
        "later": [{"id": "a1", "app": "whatsapp", "who": "Omar", "text": "zqlater hello", "due": soon, "made": then, "ask": True, "mine": True},
                  {"id": "a2", "app": "whatsapp", "who": "Omar", "text": "zqlater again", "due": soon, "made": then, "ask": True, "mine": True}],
        "trackers": {"kept": {"uni": {"name": "zqtrackers uni"}, "uni|a": {"list": "uni", "name": "zqtrackers a"}, "uni|b": {"list": "uni", "name": "zqtrackers b"}}},
        "group_projects": {"kept": {"geo": {"name": "zqgroup_projects geo", "people": ["Omar"]}, "geo|a": {"list": "geo", "name": "zqgroup_projects a", "who": "Omar"}, "geo|b": {"list": "geo", "name": "zqgroup_projects b", "who": "me"}}},
        "bills": {"kept": {f"000000000000{n}-aa": {"kind": "bill", "by": "me", "total": 4000, "coin": "JOD", "what": f"zqbills {n}", "day": then[:10], "heads": ["me", "Omar"], "own": {}} for n in (1, 2)}},
        "run_out": {"kept": {f"zqrun_out {n}": {"name": f"zqrun_out {n}", "mine": True, "on": soon[:10], "month": False, "lead": None, "quiet": False} for n in "ab"}, "said": {}},
        "explain_later": {"items": [{"id": f"e{n}", "at": secs, "where": "", "text": f"zqexplain_later {n}", "asked": "", "picture": ""} for n in "ab"], "last": None},
        "bag": {"items": {"maths|zqbag": {"what": "zqbag", "subject": "maths", "weekday": None, "on": ""}, "art|zqbag two": {"what": "zqbag two", "subject": "art", "weekday": None, "on": ""}}},
        "missions": [{"id": f"mission-{n}", "name": f"zqmissions {n}", "request": "", "made": then, "state": "done", "trip": False, "start": "", "end": "", "limit": None, "currency": "", "home": None, "places": [], "timeline": [],
                      "costs": [], "jobs": [], "before": [], "ask": "", "focus": "", "packed": False} for n in "ab"],
        "trips": [{"id": "t1", "place": "zqtrips", "start": soon[:10], "end": soon[:10], "items": [], "where": "", "said": "", "made": then, "offered": False}],
        "find_time": [{"what": "zqgatherings", "minutes": 60, "slots": [soon], "guests": [], "asked_at": then}],
        "busy_replies": {"people": [{"name": "zqbusy_replies", "id": "a@lid", "when": ["game"]}, {"name": "zqbusy_replies two", "id": "b@lid", "when": ["game"]}], "name": "Mohammed", "plain": False, "busy": None,
                         "sent": {}, "untold": []},
        "hands_free": {"people": [{"name": "zqhands_free", "id": "a@lid", "since": then, "until": "", "paused": False, "first": True},
                                  {"name": "zqhands_free two", "id": "b@lid", "since": "", "until": "", "paused": True, "first": False}]},
        "group_questions": [{"request": {"who": "Mum and Dad", "words": "zqgroup_questions"}, "people": [], "key": "g1", "start": then}],
        "answers": [{"name": "Omar", "topic": "zqanswers", "key": "q1", "sends": [{"text": "x", "at": then, "sent": "yes"}]}],
        "the_rest": {"id": "abc", "op": "zqthe_rest", "done": [], "todo": []},
        "shown": [{"id": "s1", "name": "zqshown", "does": "x", "steps": ["one"], "made": then}],
        "own_monitor": {"name": "D1", "label": "zqown_monitor", "said": "the zqown_monitor one"},
        "held_place": {"boot": 1, "front": 7, "windows": [{"id": 7, "pid": 2, "exe": "word.exe", "title": "Essay", "name": "zqheld_place essay", "kind": "app", "key": "word.exe",
                                                           "spot": {"screen": "D1", "part": [0, 0, 1, 1]}, "native": [7, False, [0, 0, 800, 600]], "work": [0, 0, 800, 600], "minimised": False}]},
        "clean_slate": {"boot": 1, "front": 0, "windows": [{"id": 8, "pid": 3, "exe": "word.exe", "title": "Notes", "name": "zqclean_slate notes", "kind": "app", "key": "word.exe",
                                                            "spot": {"screen": "D1", "part": [0, 0, 1, 1]}, "native": [8, False, [0, 0, 800, 600]], "work": [0, 0, 800, 600], "minimised": False}]},
        "layouts": {"zqlayouts": [], "zqlayouts b": []},
        "mail_watch": {"people": [{"name": "zqwatches Omar", "since": then}], "told": ["1"], "taught": 0},
        "page_watch": {"items": [{"id": "p1", "kind": "page", "url": "https://example.com/zqwatches", "next": 0, "what": "zqwatches page"}], "news": []},
        "paper": {"topics": ["zqtopics", "zqtopics b"]},
        "made_playlists": [{"uri": "spotify:playlist:1", "name": "zqplaylists", "what": "calm", "minutes": 60, "songs": [], "at": secs}],
        "spending": {"settings": {"mailbox": "zqspending@example.com", "active": True}, "months": {}},
        "chase_emails": [{"id": "a1", "due": soon, "mail": {"who": "Nila Vale", "address": "nila@example.com", "conversation": "thread", "subject": "zqchase_emails", "sent": then}}],
        "orders": {"settings": {}, "looked": then, "parcels": [{"id": "o1", "item": "zqorders lamp", "shop": "Shop", "status": "shipped", "at": then, "expected": "", "mail": ""}], "subs": [], "closed": {}, "fakes": [], "said": {}},
        "mock_exam": {"name": "zqmock_exam", "topic": "motion", "questions": [{"topic": "speed", "question": "How do you find average speed?", "points": ["Divide distance by time"]}]},
        "ias": {"topic": {"physics": "zqias beam"}}, "exam_season": {"on": {"since": day}, "exams": {"zqexam_season|Paper 1|2099-05-05": {"subject": "zqexam_season", "paper": "Paper 1", "when": "2099-05-05"}}}, "past_papers": [{"id": f"p{n}", "at": then, "name": f"zqpast_papers {n}", "subject": "Physics", "got": 5, "of": 9, "left_out": 0, "lost": [{"question": "1", "topic": "zqpast_papers waves", "why": "", "scheme": "", "marks": 4}]} for n in (1, 2)], "quiz": {"topics": {"Chemistry": {"zqquiz": {"last": [1.0], "asked": 2, "points": 1.0, "due": day}}}, "recent": {}},
        "research": [{"asked": then, "topic": "zqjobs moons", "state": "done", "file": ""}, {"asked": now.isoformat(), "topic": "zqjobs suns", "state": "done", "file": ""}],
        "cloud": {"session": "session_zqcloud"}, "projects": {"shots": {"zqprojects": dict.fromkeys(("now", "threads", "read", "ideas", "next", "latest", "chan"))}, "previews": [], "links": {}}, "toddle": {"zqschool": 1}, "profiles": [{"name": n, "account": f"zqprofiles{n}@example.com", "browser": "chrome", "folder": ""} for n in ("school", "home")], "apps": [], "storage": {}, "cache": {},
        "designs": {"designs": {k: {"name": "zqdesigns", "asked": "", "made": day, "at": 0, "v": 1, "gone": gone, "versions": [{"rev": k, "design": READY[0]["design"]}]} for k, gone in (("d1", ""), ("d2", now.isoformat()))}},
        "character": {"name": "Zqcharacter", "trait": "a sleepy zqcharacter", "manner": "slow", "look": "sun", "lines": {}},
        "dreams": [{"id": "w1", "raw": {**GLASS, "title": "zqdreams"}, "seed": 1, "asked": "", "made": day}],
        "flashcards": [{"id": str(n), "title": f"zqflashcards {n}", "cards": [{"question": "Unit of force?", "answer": "Newton", "source": "Forces", "step": 0, "due": day}]} for n in (1, 2)],
        "palaces": {"palaces": {k: {**ENZYMES, "title": "zqpalaces", "topic": "enzymes", "made": day, "gone": gone} for k, gone in (("m1", ""), ("m2", now.isoformat()))}},
        "gadgets": {"tools": {k: {**GRADES, "name": "zqgadgets", "asked": "", "made": day, "v": 1, "rev": k, "parts": GRADES, "gone": gone} for k, gone in (("g1", ""), ("g2", now.isoformat()))}},
        "kept_back": ["Sara wrote about zqkept_back.", "zqkept_back two"],
        "needle": {"playlist": "zqneedle songs"}, "taught_skills": {"taught": {"zqtaught": "zqtaught words", "zqtaught-two": "zqtaught more"}, "phrases": {"polish my zqtaught": ["zqtaught"]}},
        "friends": {"friends": {f"f{n}": {"name": f"zqfriends {n}", "secret": "A" * 43, "ours": "A" * 43, "theirs": "A" * 43, "since": secs, "sure": True} for n in ("one", "two")}},
        "friend_asks": {"asks": [], "came": [{"q": "0" * 16, "from": "fone", "kind": "question", "body": {"text": "zqfriends coming?", "want": True}, "at": now.isoformat(), "told": 0, "last": "", "left": False}], "news": []},
        "friend_plans": [{"id": "ab" * 8, "mine": False, "from": "fone", "what": "zqfriends Aqaba", "trip": True, "first": day, "last": soon[:10], "long": 1, "with": [], "made": now.isoformat(), "state": "asked", "tell": "", "told": 1, "last_told": then}],
        "setups": {"me": "a" * 12, "on": True, "computers": {c * 12: {"name": f"zqsetups {c}", "system": "win", "at": then, "apps": [{"name": "Spotify", "id": "Spotify.Spotify", "source": "winget"}], "by_hand": [], "settings": {"dark": True}, "jarvis": {}} for c in "ab"}},
        "guard": {"on": False, "pin": None, "seen": [{"id": c * 16, "at": secs, "locked": True, "photo": True} for c in "ab"]},
        "friend_help": [{"id": "cd" * 8, "mine": False, "who": "fone", "area": "printer", "what": "zqfriends LaserJet", "state": "open", "found": [], "tried": [], "wants": None, "tell": "", "told": True, "at": now.isoformat(), "n": 1, "m": 1}],
        "friend_beams": {"beams": [{"id": "ef" * 8, "mine": False, "who": "fone", "files": [{"name": "zqfriends clip.mp4", "size": 5}], "state": "came", "at": now.isoformat(), "told": 1, "last": now.isoformat()}], "known": ["fone"], "said": {}},
        "friend_tricks": [{"from": "fone", "name": "zqfriends trick", "body": {}, "at": now.isoformat(), "told": True}],
    }
    for n in (1, 2):
        track = w / "Hum tracks" / f"{n:032x}"
        track.mkdir(parents=True)
        name = f"zqhum_tracks {n}"
        (track / "score.json").write_text(json.dumps({"name": name, "wav": name+".wav", "changed": n}))
        (track / (name+".wav")).write_bytes(b"zqhum_tracks")
    for name, text in kept["taught_skills"]["taught"].items():
        (folder / "home" / ".claude" / "skills" / name).mkdir(parents=True)
        (folder / "home" / ".claude" / "skills" / name / "SKILL.md").write_text(text, encoding="utf-8")
    from jarvis.offline_later import Request
    offline = [Request(n * 32, f"Explain zqoffline_later {n}", secs) for n in "ab"]
    kept["offline"] = [{**vars(i), "stamp": i.stamp()} for i in offline]
    for name, d in kept.items():
        (w / f".jarvis_{name}.json").write_text(json.dumps(d), encoding="utf-8")
    (w / "pipelines.json").write_text(json.dumps({"pipelines": [{"name": f"zqroutines {n}", "kind": "open", "steps": [{"tool": "open", "target": "Word"}], "triggers": [f"zqroutines {n}"]} for n in "ab"]}))
    (w / ".jarvis_vaults.db").write_text("zqindex")
    (w / ".jarvis_documents.db").write_text("zqdocuments")
    (w / ".jarvis_documents_allowed").write_text("yes")
    (folder / "voices").mkdir(exist_ok=True)
    (folder / "voices" / ".signature.png").write_bytes(b"zqsignature")
    (w / ".jarvis_sources.json").write_text(json.dumps([dict(id=n, project="zqsources", quote="Field notes", title="Study", url="https://example.com", reference="Study", inline="") for n in "ab"]))
    (w / ".jarvis_guard_photos").mkdir()
    for c in "ab":
        (w / ".jarvis_guard_photos" / f"{c * 16}.jpg").write_text("zqguard")
    from jarvis import downloads_fs, version_fs, version_store

    store = version_store.Store(w / "versions")
    for name in ("a", "b"):
        draft = folder / f"zqversions {name}.md"
        draft.write_text("Draft")
        store.capture(store.track(draft, mode=1), version_fs.mark(draft))
    from jarvis.screenshot_store import Store as ScreenshotStore

    photos = w / ".jarvis_photos"
    photos.mkdir()
    (photos / "photos.sqlite3").write_bytes(b"zqphoto_finder")
    review = w / ".jarvis_photo_review"
    review.mkdir()
    (review / "review.sqlite3").write_bytes(b"zqdouble_photos")
    copies = w / ".jarvis_double_files"
    copies.mkdir()
    (copies / "review.sqlite3").write_bytes(b"zqdouble_files")
    shots = ScreenshotStore(w)
    with shots.db() as db:
        for n in (1, 2):
            picture = folder / f"Bus times {n}.png"
            picture.write_bytes(b"picture")
            db.execute("INSERT INTO shots VALUES (?,?,?,?,?,?)", (str(n), str(picture), f"zqscreenshots {n}.png", secs, "Bus times",
                                                                  version_fs.identity(downloads_fs.stamp(picture))))
    record = {"rel": "a.docx", "size": 1, "mtime": 1, "hash": "a" * 64, "at": secs, "checked": secs, "older": []}
    (w / ".jarvis_self_backup.json").write_text(json.dumps({"folder": str(folder / "zqself_backup"), "disk": [1, 2], "last": "", "copies": []}), encoding="utf-8")
    (w / ".jarvis_backups.json").write_text(json.dumps({"place": {"kind": "drive", "name": "the drive zqbackups", "root": str(folder / "stick"), "others": False, "folder": "PC", "id": "x"},
                                                        "chosen": {str(folder / "zqbackups essay.docx"): {"folder": False, "at": day}}, "of": "x",
                                                        "files": {str(folder / f"zqbackups {n}.docx"): record for n in ("essay", "IA")}}), encoding="utf-8")
    device = {"name": "", "heard": "zqwifi phone", "kind": "phone", "maker": "", "ip": "192.168.1.7", "home": "aa:bb:cc:00:00:01", "first": day, "last": day, "told": True, "base": True}
    (w / ".jarvis_wifi.json").write_text(json.dumps({"homes": {"aa:bb:cc:00:00:01": {"home": True, "name": "zqwifi home", "at": day}}, "devices": {"aa:bb:cc:00:00:02": device}}), encoding="utf-8")
    for key, gone in (("a" * 12, ""), ("b" * 12, now.isoformat())):
        (folder / "Jarvis apps" / key).mkdir(parents=True)
        (folder / "Jarvis apps" / key / "app.html").write_text("zqgadget_apps")
    (folder / "Jarvis apps" / "apps.json").write_text(json.dumps({k * 12: {"name": f"zqgadget_apps {k}", "first": "", "rev": "1", "at": [], "gone": gone} for k, gone in (("a", ""), ("b", now.isoformat()))}))
    (w / "before-linking-20260101").mkdir()
    (w / "before-linking-20260101" / "notes.md").write_text("zqcopies")
    (folder / "notes.md").write_text("# People\n\n- Omar, zqnotes from padel\n- Lina, zqnotes sister\n\n# Places\n\n- the zqnotes gym\n", encoding="utf-8")
    (folder / "contacts.md").write_text("<!-- kept -->\n# People\n- Omar: 079 123 4567, discord zqpeople\n- Lina: +962 79 555 1234, zqpeople\n", encoding="utf-8")
    logs = folder / "logs"
    logs.mkdir()
    (logs / f"jarvis-{now:%Y-%m-%d}.jsonl").write_text("".join(json.dumps({"ts": t, "session": "s", "event": "exchange", "text": f"zqtalk {i}", "reply": "Very good."}) + "\n" for i, t in enumerate((then, now.isoformat()))), encoding="utf-8")
    b = build(folder)
    known.newsletter_history(b).claim('zqnewsletters')
    return b


def build(folder: Path, cfg=None):
    """Jarvis started, with these files."""
    from jarvis.brain import Brain
    from jarvis.cache import ResponseCache
    from jarvis.config import load_config
    from jarvis.convlog import make_log
    from jarvis.copied import Copied
    from jarvis.focus import make_focus
    from jarvis.memory import make_memory
    from jarvis.my_notes import MyNotes
    from jarvis.notes import Notes
    from jarvis.reminders import Reminders

    cfg = cfg or load_config()
    w = folder / "workspace"
    cfg.codex["workspace"] = str(w)
    cfg.raw["trackers"], cfg.raw["debug_log"] = {"enabled": True}, {"enabled": True, "folder": str(folder / "logs")}
    cfg.raw["pipelines"] = {**cfg.raw["pipelines"], "file": str((folder if (folder / "pipelines.json").exists() else w) / "pipelines.json")}
    cfg.raw["messages"] = {**(cfg.raw.get("messages") or {}), "contacts_file": str(folder / "contacts.md")}
    notes, reminders = Notes(folder / "notes.md"), Reminders(w / ".jarvis_reminders.json")
    b = Brain(cfg, notes=notes, cache=ResponseCache(w / ".jarvis_cache.json"), log=make_log(cfg), reminders=reminders, focus=make_focus(cfg, reminders))
    from jarvis.own_monitor import OwnMonitor

    b.actions.screen.own = OwnMonitor(None, None, file=w / ".jarvis_own_monitor.json")  # read the made-up monitor on either OS
    from jarvis.gadget_apps import Windows

    b.gadgets.apps.apps = Windows(folder / "Jarvis apps", list, list)
    b.use_memory(make_memory(cfg, no_model, notes))
    b.use_copied(Copied(None))
    b.use_my_notes(MyNotes(folder / "own" / "My notes.txt"))
    b.friend_talk.friends.relay = types.SimpleNamespace(post=lambda topic, sealed: None)  # disconnecting tells them
    for k in KINDS:  # nothing of whoever runs this may be within reach
        for f in b.known._files(k) if b.known._it(k) else ():
            assert f.is_relative_to(folder), k.key
    return b


def no_browser(*a, **k):
    from jarvis.own_chrome import ChromeError

    raise ChromeError("no browser in a test")


def no_model(*a, **k):
    raise AssertionError("no model is needed")


LEFT = {"copy_picture", "what_colour", "chrome", "phones", "copied", "rewind", "voice", "recorded_voice", "mood", "my_notes", "repeats", "study"}  # nothing of theirs is in full()'s files


@pytest.fixture
def his(tmp_path, monkeypatch):
    return full(tmp_path, monkeypatch), tmp_path


def anywhere(folder: Path, word: str) -> list[str]:
    def words(f):
        data = f.read_bytes()
        # The head of a database holds the number of the SQLite that wrote it, and 3.46.1 is written as ".zq".
        return data[100 if data.startswith(b"SQLite format 3\0") else 0:].decode("utf-8", errors="ignore")

    return [str(f.relative_to(folder)) for f in folder.rglob("*") if f.is_file() and word in words(f)]


WORD = {"people": "zqpeople"}
SHOWN = {"last_place": "school", "mind_maps": "zqmind maps", "speaking_partner": "answers", "guard": "someone"}  # what is in the rows of a kind that shows only how much there is
FILLED = [k.key for k in KINDS if k.key not in LEFT | {"computer"}]


def test_all_of_it_is_shown_and_can_be_deleted(on_a_pc, his):
    """Every kind in turn, on one Jarvis. The words are looked for in every file there is, not only in the ones he names."""
    b, folder = his
    for key in FILLED:
        word, k = "zq" + key, BY_KEY[key]
        assert anywhere(folder, word), key
        shown = kinds(b)[key]
        assert shown["there"] and not shown["trouble"], shown
        if k.rows:
            rows = b.known.rows(key)["rows"]
            assert rows and (key == "copies" or any(SHOWN.get(key, word) in r["text"].lower() for r in rows)), (key, rows)
            assert len({r["id"] for r in rows}) == len(rows) == (shown["count"] if key != "talk" else 2)
            if len(rows) > 1 and key not in ("trackers", "group_projects"):  # one of them, and the others stay
                got = b.known.delete(key, [rows[0]["id"]])
                assert got["ok"], (key, got)
                left = b.known.rows(key)["rows"]
                assert [r["text"] for r in left] == [r["text"] for r in rows[1:]], key
        got = b.known.delete(key)
        assert got["ok"] and not got["kind"]["there"], (key, got)
        assert not anywhere(folder, word), key
    again = build(folder)
    assert not [k["key"] for k in again.known.kinds() if k["key"] in FILLED and k["there"]]


def test_everything_at_once_but_the_ways_in_and_settings(his):
    b, folder = his
    (folder / "workspace" / ".jarvis_volumes.json").write_text("{}")
    (b.actions.chrome.folder / "Default").mkdir(parents=True, exist_ok=True)
    (b.actions.chrome.folder / "Default" / "Cookies").write_text("signed in")
    got = b.known.delete_everything()
    assert got["ok"], got
    assert not anywhere(folder, "zq")
    assert (folder / "workspace" / ".jarvis_volumes.json").exists() and (b.actions.chrome.folder / "Default" / "Cookies").exists()
    b.actions.chrome.close = lambda: None
    assert kinds(b)["chrome"]["there"]
    assert b.known.delete("chrome")["ok"] and not b.actions.chrome.folder.exists() and not kinds(b)["chrome"]["there"]


def test_what_was_said_of_it_goes_with_it(his):
    b, folder = his
    b.history.append(("I play zqfacts on Sundays", "Noted, sir."))
    row = next(r for r in b.known.rows("facts")["rows"] if "play" in r["text"])
    b.known.delete("facts", [row["id"]])
    assert not any("zqfacts" in str(h) for h in b.history)
    assert "play" not in b.memory.handle("put that back") if b.memory.handle("put that back") else True
    assert [f.text for f in b.memory.facts] == ["My cat is called zqfacts Biscuit"]


def test_notes_keep_their_headings(his):
    b, folder = his
    b.known.delete("notes", [b.known.rows("notes")["rows"][0]["id"]])
    assert (folder / "notes.md").read_text(encoding="utf-8") == "# People\n\n- Lina, zqnotes sister\n\n# Places\n\n- the zqnotes gym\n"
    b.known.delete("people")
    assert (folder / "contacts.md").read_text(encoding="utf-8").startswith("<!-- kept -->\n# People\n")


def test_it_never_says_gone_when_it_isnt(his, monkeypatch, capsys):
    b, folder = his
    monkeypatch.setattr(type(b.habits), "_save", lambda self: None)  # a full disk
    got = b.known.delete("habits")
    assert not got["ok"] and "may come back" in got["said"]
    monkeypatch.setattr(b.paper, "_save", lambda: (_ for _ in ()).throw(OSError("full")))
    got = b.known.delete("topics")
    assert not got["ok"]
    monkeypatch.setattr(b.week.diary, "kept", None)  # what can't be read isn't shown as nothing
    assert kinds(b)["week"]["trouble"] and kinds(b)["week"]["there"] and b.known.rows("week")["trouble"]
    got = b.known.delete_everything()
    assert not got["ok"] and "Your week" in got["said"]
    assert "zq" not in capsys.readouterr().out


def test_one_being_switched_off_leaves_nothing_behind_unseen(his):
    b, folder = his
    b.habits = None
    k = kinds(b)["habits"]
    assert k["off"] and k["there"] and not k["list"]
    assert b.known.delete("habits")["ok"] and not anywhere(folder, "zqhabits")


def test_a_skill_the_user_changed_stays_theirs(his):
    b, folder = his
    skills = folder / "home" / ".claude" / "skills"
    (skills / "zqtaught" / "SKILL.md").write_text("my own words now", encoding="utf-8")
    assert b.known.delete("taught")["ok"] and not b.skill_maker.taught and not b.skill_maker.phrases
    assert (skills / "zqtaught" / "SKILL.md").read_text(encoding="utf-8") == "my own words now" and not (skills / "zqtaught-two").exists()


# ---------- asking for it ----------
@pytest.mark.parametrize("text", ["Show me what you know about me", "show me everything you know about me", "Show me all you've got on me", "what do you keep about me?", "What data do you have on me?",
                                  "what data do you keep about me", "Show me my data", "What info have you got about me?"])
def test_opening_it(brain, text):
    asked = []
    brain.known.show = lambda *a: asked.append(a)
    said = brain.instant(text)
    assert asked == [("open", "")] and "delete any" in said.text and said.details == {"local": "known"}
    assert brain.instant("close it").text == "Very good, sir." and asked[-1] == ("close", "")


@pytest.mark.parametrize("text", ["What leaves my computer?", "what data leaves this computer", "What do you send to ChatGPT?", "who sees my data?", "Is my data private?", "what do you share with others"])
def test_what_leaves(brain, text):
    asked = []
    brain.known.show = lambda *a: asked.append(a)
    said = brain.instant(text).text
    assert asked == [("open", "leaves")] and "ChatGPT" in said and "voice stays" in said


@pytest.mark.parametrize("text", ["what do you know about me?", "show me what you know about volcanoes", "show me my notes", "what do you know about my data", "open my data folder", "close it", "what did you send to Omar?",
                                  "show me the data on inflation", "what do you share with Friday"])
def test_not_for_the_page(brain, text):
    brain.known.show = lambda *a: pytest.fail("not asked for")
    assert brain.known.handle(text) is None


def test_away_from_the_computer(brain):
    brain.known.show = lambda *a: pytest.fail("nobody is there to see it")
    brain.away_speaker = object()
    assert "at the computer" in brain.known.handle("show me what you know about me")
    brain.away_speaker, brain.known.show = None, None
    assert "display on" in brain.known.handle("show me what you know about me")


# ---------- the page's address ----------
@pytest.fixture
def web(his):
    from jarvis.hud import Hud

    hud = Hud(his[0].cfg, port=0)
    hud.brain = his[0]
    hud.start(open_window=False)

    def call(path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", hud.port, timeout=20)
        c.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        return r.status, r.read()
    yield hud, call
    hud.stop()


def test_over_the_wire(web, his):
    hud, call = web
    b, folder = his
    status, got = call("/api/known")
    got = json.loads(got)
    assert status == 200 and {"groups", "kinds", "leaves", "stays"} <= set(got) and "zqfacts" not in json.dumps(got)
    rows = json.loads(call("/api/known?kind=facts")[1])["rows"]
    assert len(rows) == 2 and call("/api/known?kind=nonsense")[0] == 404 and call("/api/known?kind=voice")[0] == 404
    for bad in ({}, {"kind": "facts"}, {"kind": "facts", "all": 1}, {"kind": "facts", "ids": []}, {"kind": "facts", "ids": [1]}, {"kind": "nonsense", "all": True}, {"everything": True}, {"kind": "facts", "ids": ["x"], "all": True}):
        assert call("/api/known", bad)[0] == 400, bad
    assert len(b.memory.facts) == 2
    assert call("/api/known", {"kind": "facts", "all": True}, Origin="http://evil.example.com")[0] == 403
    status, got = call("/api/known", {"kind": "facts", "ids": [rows[0]["id"]]})
    assert json.loads(got)["ok"] and len(b.memory.facts) == 1
    assert call("/api/known", {"do": "opened"})[0] == 200 and b.known.up


def test_not_while_someone_is_watching_a_show(web, his):
    hud, call = web
    hud.bus.showcase = {"show": {"cue": "x"}}
    assert call("/api/known")[0] == 404 and call("/api/known?kind=facts")[0] == 404
    assert call("/api/known", {"kind": "facts", "all": True})[0] == 409 and len(his[0].memory.facts) == 2


def test_what_was_said_leaves_the_screen_too(web, his):
    hud, call = web
    b = his[0]
    b.known.show = hud.show_known
    hud.bus.publish("reply", text="zqtalk", model="instant", seconds=0)
    hud.stage.put_up("An answer", "zqtalk")
    assert call("/api/known", {"kind": "talk", "all": True})[0] == 200
    assert not hud.bus.log and not hud.stage.cards and b"zqtalk" not in call("/api/info")[1]


# ---------- on both computers ----------
from test_shared import linked, two  # noqa: E402, F401


def page_of(c) -> Known:
    c.brain.shared, c.brain.known, c.brain._forget, c.brain.leaving, c.brain.away_speaker = c.shared, None, lambda concerns: None, None, None
    c.brain.cfg = types.SimpleNamespace(raw={}, codex={"workspace": str(c.root)}, path=Path)
    c.brain.known = Known(c.brain)
    return c.brain.known


def test_deleted_on_both(linked):  # noqa: F811
    pc, mac = linked.pc, linked.mac
    pc.memory.facts = [memory_fact("I play padel"), memory_fact("I like tea")]
    pc.memory._save()
    pc.notes.path.write_text("# People\n- Omar from padel\n- Lina\n", encoding="utf-8")
    pc.mine.path.parent.mkdir(exist_ok=True)
    linked.go(5)
    assert len(mac.memory.facts) == 2 and "Omar" in mac.notes.path.read_text(encoding="utf-8")
    page = page_of(mac)
    k = next(k for k in page.kinds() if k["key"] == "facts")
    assert k["shared"] and page.page()["other"]
    assert page.delete("facts")["ok"] and page.delete("notes", [page.rows("notes")["rows"][0]["id"]])["ok"]
    linked.go(5)
    assert not pc.memory.facts and pc.notes.path.read_text(encoding="utf-8") == "# People\n- Lina\n"


def test_closed_straight_after_deleting(linked):  # noqa: F811
    """All facts deleted and closed before the next look: starting again used to take that for a lost file, and put them back."""
    pc, mac = linked.pc, linked.mac
    pc.memory.facts = [memory_fact("I play padel")]
    pc.memory._save()
    linked.go(5)
    assert page_of(pc).delete("facts")["ok"]
    pc.crash()
    pc.on()
    linked.go(5)
    assert not pc.memory.facts and not mac.memory.facts


def test_deleted_while_sharing_has_stopped(linked):  # noqa: F811
    pc, mac = linked.pc, linked.mac
    pc.memory.facts = [memory_fact("I play padel")]
    pc.memory._save()
    linked.go(5)
    pc.shared.trouble = "the folder has been taken out of Syncthing"
    pc.shared._checked = pc.shared.clock()
    assert page_of(pc).delete("facts")["ok"]
    pc.shared.trouble = ""
    linked.go(5)
    assert not pc.memory.facts and not mac.memory.facts


def memory_fact(text):
    from jarvis.memory import Fact

    return Fact(text, 1_700_000_000.0)


def test_last_place_needs_an_unlocked_local_display(web, his, monkeypatch):
    _, call = web
    b, _ = his
    path = "/api/known?kind=last_place"
    assert b"school" in call(path)[1]
    monkeypatch.setattr(b.actions, "_locked", lambda: True)
    status, body = call(path)
    assert status == 403 and b"school" not in body
    assert call("/api/known", {"kind": "last_place", "all": True})[0] == 403
    monkeypatch.setattr(b.actions, "_locked", lambda: False)
    monkeypatch.setattr(b, "remote", types.SimpleNamespace(at_it=lambda: True))
    assert call(path)[0] == 403
    monkeypatch.setattr(b, "remote", None)
    assert b"school" in call(path)[1]


def test_deleting_a_conversation_forgets_the_last_request_and_retry(his):
    b, _ = his
    text = "Open Nima's project"
    b.what_heard.note(text, text, [])
    b.what_heard.handle("That's not what I said")
    b.ways.note(text, [{"tool": "open", "target": "Nima's project", "error": "Missing"}])
    assert b.what_heard.asking() and b.ways.ours("Try it another way")
    assert b.known.delete("talk")["ok"]
    assert not b.what_heard.asking() and not b.what_heard.card
    assert "Nima" not in b.what_heard.handle("What did you hear?")
    assert not b.ways.ours("Try it another way") and "Nima" not in str(vars(b.ways))


def test_temporary_picture_text_is_also_clearable(his):
    b, folder = his
    b.copy_picture.recent = ("zqcopy_picture", "text", "")
    assert kinds(b)["copy_picture"]["there"] and not anywhere(folder, "zqcopy_picture")
    assert b.known.delete("copy_picture")["ok"] and b.copy_picture.recent is None
