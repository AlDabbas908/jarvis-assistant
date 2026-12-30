"""The portable part of known.KINDS. Never walk a folder or copy a store wholesale.

Each adapter projects live objects into records. The same checks run in both directions.
An unrecognised kind has no writer. A new kind needs an explicit decision in the coverage test.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import date, datetime

from . import known, new_pc, new_pc_settings, own_character, pipeline_files, pipelines, release, shared
from .backup_store import Trouble
from .locked_backup import LIMIT, UNFIT, read
from .mac import IS_MAC
from .secrets_out import without_secrets
from .wake_up import is_film

# These are records, not file names. Settings live outside the workspace inventory.
PORTABLE = {
    "facts": "memory", "notes": "notes", "my_notes": "my_notes", "places": "leaving",
    "reminders": "reminders", "repeats": "repeats", "trackers": "trackers",
    "group_projects": "group_projects", "bag": "bag", "routines": "pipelines",
    "character": "maker_of_characters.own",
}
LABEL = {"facts": "Memory", "notes": "Remembered notes", "my_notes": "Spoken notes", "places": "Places",
         "reminders": "Reminders and alarms", "repeats": "Repeating reminders", "trackers": "Lists",
         "group_projects": "Group projects", "bag": "School bag", "routines": "Tricks", "character": "Character", "settings": "Settings"}
LEFT_OUT = {
    # Credentials, trust, identity, biometrics, addresses and machine-specific state.
    "people", "voice", "recorded_voice", "room_ears", "wifi", "guard", "chrome", "profiles", "friends", "phones",
    "game_server", "cloud", "copies", "computer", "backups", "self_backup", "setups", "own_monitor", "pc_changes",
    "mods", "tuned_games", "layouts", "held_place", "kept_back", "clean_slate", "versions", "documents", "index",
    # Instructions, jobs, permissions, code, outgoing work, unreviewed rules and learned behaviour.
    "corrections", "taste", "heard", "habits", "one_jobs", "reactions", "later", "missions", "gatherings", "answers",
    "busy_replies", "shown", "watches", "taught", "gadgets", "gadget_apps", "jobs", "projects",
    # Histories, caches, media, documents, account-derived and transient activity.
    "sources", "mood", "talk", "time", "open", "tab_lists", "had_open", "week", "diary", "study", "deeds",
    "photo_finder", "screenshots", "what_colour", "dictations", "rewind", "copied", "trips", "topics", "needle", "dreams", "palaces",
    "designs", "playlists", "spending", "orders", "school", "ias", "flashcards", "quiz", "mock_exam", "past_papers",
    "exam_season", "explain_later", "hum_tracks", "presenting", "speaking_partner", "walk",
    # Added since: a signature, permissions, sends, learned words, other people's names, this computer's own files.
    "signature", "shortcuts", "phone_buttons", "last_place", "move", "hands_free", "offline_later", "group_questions", "chase_emails", "newsletters",
    "misheard", "which", "bills", "the_rest", "double_photos", "double_files", "copy_picture", "pacing", "essay", "reusable_texts", "run_out", "mind_maps",
}
SCHEMA = 1
MOST = 4000
# In addition to Jarvis's normal secret detector, omit the *whole record* for labelled
# credentials, signed links, bearer strings and access grants, even in free text.
_PRIVATE = re.compile(r"(?i)\b(?:pass[\s_-]?(?:words?|phrases?|codes?)|passwd|pwd|cookies?|bearer|authorization|"
                      r"(?:api|private|access|refresh|secret|session|auth|signing|client|ssh)[ _-]?(?:keys?|secrets?|tokens?|ids?)|"
                      r"tokens?|secrets?|sessionid|passcode|(?:remember|allow)[ _-]always|always[ _-]allow|remember(?:ed)? (?:my |the )?yes|(?:sign|log)[ -]?in (?:code|link))\b"
                      r"|(?:https?://\S*[?@#]|[a-z0-9_+/=-]{40,}|-----BEGIN )")


def sources(brain):
    for k in known.KINDS:
        if k.key in PORTABLE and (it := known._at(brain, PORTABLE[k.key])) is not None:
            yield k.key, it
    if getattr(brain, "settings", None):
        yield "settings", brain.settings


def path_of(key, it):
    if key == "settings":
        from .config import SETTINGS
        return it.cfg.folder / SETTINGS
    return getattr(it, "file" if key in ("trackers", "bag", "group_projects", "places") else "path", None)


def require(ok):
    if not ok:
        raise ValueError


def _date(s):
    if s:
        require(date.fromisoformat(s).isoformat() == s)
    else:
        require(s == "")


def _time(s):
    t = datetime.fromisoformat(s)
    require(t.tzinfo is None and 1970 <= t.year < 2100)
    return t


def _plain(s, most=512):
    return isinstance(s, str) and 0 < len(s) <= most and s.isprintable()


def _fits(v):
    """Whether the backup can hold every word of it: one that can't must not stop the rest."""
    if isinstance(v, str):
        return len(v) <= 65536 and not UNFIT.search(v)
    if isinstance(v, dict):
        return all(_fits(k) and _fits(x) for k, x in v.items())
    return all(map(_fits, v)) if isinstance(v, (list, tuple)) else True


def _private(v):
    if isinstance(v, str):
        return bool(_PRIVATE.search(v)) or without_secrets(v) != v
    if isinstance(v, dict):
        return any(_private(k) or _private(x) for k, x in v.items())
    return isinstance(v, list) and any(map(_private, v))


def _check_repeat(v):
    from .schedule import Rule, SHORTEST

    require(set(v) == {"what", "rule", "kind", "paused", "made", "skip"} and v["kind"] in ("reminder", "alarm"))
    require(type(v["paused"]) is bool and (_plain(v["what"], 1000) or v["kind"] == "alarm" and v["what"] == ""))
    require(v["kind"] != "alarm" or not is_film(v["what"]))
    require(isinstance(v["made"], str))
    if v["made"]:
        _time(v["made"])
    require(isinstance(v["skip"], str) and len(v["skip"]) < 2000)
    for s in v["skip"].split():
        _time(s)
    r = Rule(**v["rule"])
    require(asdict(r) == v["rule"] and type(r.at) is list and type(r.days) is list and len(r.at) <= 24 and len(r.days) <= 7)
    require(all(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t) for t in r.at) and all(type(d) is int and d in range(7) for d in r.days))
    require(all(type(n) is int and 0 <= n <= 1440 for n in (r.weeks, r.every, r.minutes)) and r.weeks >= 1)
    require(not r.minutes or r.minutes >= SHORTEST)
    require(re.fullmatch(r"(?:-1|[1-4] [0-6]|-1 [0-6]|[1-9]|[12]\d|3[01])?", r.month))
    _date(r.start)
    _date(r.until)
    require(not r.start or 1970 <= date.fromisoformat(r.start).year < 2100)
    require((r.start or not r.every and r.weeks == 1) and (r.minutes or r.at and (r.month or r.every or r.days)))


# Unlike a public pipeline file this can contain a fixed message or a deletion.
# It can never start from an imported trigger or a plan, and every run asks again.
ASK_AGAIN = {"message": {"tool", "target", "to", "text"}, "email_delete": {"tool", "target"},
             "calendar_delete": {"tool", "target"}, "recycle_bin": {"tool", "target"}}


def trick(v):
    require(set(v) == {"name", "steps", "triggers"} and re.fullmatch(r"[^\W_][\w' -]{1,49}", v["name"]))
    require(type(v["triggers"]) is list and len(v["triggers"]) <= pipelines.KEEP_TRIGGERS)
    require(all(_plain(x, 100) and re.fullmatch(r"[\w' -]+", x) for x in v["triggers"]))
    steps = v["steps"]
    require(type(steps) is list and 0 < len(steps) <= pipeline_files.MOST_STEPS and len(encoded_sorted(steps)) <= 2500)
    for i, s in enumerate(steps):
        tool = s["tool"]
        require(all(type(x) is int and 0 <= x <= 100 if k == "count" else _plain(x) for k, x in s.items()))
        if tool in ASK_AGAIN:
            require(i == len(steps) - 1 and set(s) <= ASK_AGAIN[tool])
            if tool == "message":
                require(s.get("target", "") in ("", "whatsapp", "discord") and re.fullmatch(r"[\w +'’-]{1,60}", s["to"]))
                require(_plain(s["text"]) and not re.search(r"[{}<>\\]|\[\[|://", s["text"]))
            elif tool == "recycle_bin":
                require(s["target"] == "empty")
            else:
                require(re.fullmatch(r"[\w .,'’-]{1,100}", s["target"]))
        else:
            require(pipeline_files.step_of(s) == s)
            if tool == "open_url":
                require(not re.search(r"[?#@%]", s["target"]))
    return pipelines.Pipeline(v["name"], pipelines.kind_of(steps), steps, v["triggers"], taught=True, restored=True)


def _setting(it, k, v):
    require(new_pc_settings.his_fits(k, v))
    s = next((s for s in it._all() if s.key == k), None)
    require(s and (s.kind != "choice" or any(type(a) is type(v) and a == v for a, _ in it._options(s))))
    require(it._checked(s, v) == v)


def check(key, it, k, v):
    """Keys are checked too. Nothing here is ever interpreted as a destination."""
    require(_plain(k) and _fits(v) and not _private(k) and not _private(v))
    if key == "settings":
        _setting(it, k, v)
    elif key == "facts":
        require(set(v) == {"text", "at", "until"} and _plain(v["text"], 2000))
        require(type(v["at"]) in (int, float) and 0 <= v["at"] < 4102444800)
        _date(v["until"])
        from .memory import fact_key
        require(k == fact_key(v["text"]))
    elif key == "notes":
        require(set(v) == {"under", "line"} and _plain(v["line"], 8000) and not v["line"].startswith("#"))
        require(v["under"] == "" or _plain(v["under"], 200))
        require("<!--" not in v["line"] + v["under"] and k == shared._key(v["under"].lower(), v["line"]))
    elif key == "my_notes":
        from .my_notes import _STAMP
        require(re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d(?::\d\d)?(?:#\d{1,4})?", k))
        _time(k.split("#")[0])
        require(isinstance(v, str) and not any(_STAMP.match(line) for line in v.splitlines()))
    elif key == "places":
        require(set(v) == {"lat", "lon", "label"} and (v["label"] == "" or _plain(v["label"], 200)))
        for field, cap in (("lat", 90), ("lon", 180)):
            require(type(v[field]) in (float, int) and abs(v[field]) <= cap)
    elif key == "reminders":
        from .reminders import Reminder
        require(set(v) - {"instant"} == {"due", "kind", "what"})
        require(v["kind"] in shared.Once.KINDS and (v["what"] == "" or _plain(v["what"], 2000)))
        require(v["kind"] != "alarm" or not is_film(v["what"]))
        due = _time(v["due"])
        if "instant" in v:
            fixed = datetime.fromisoformat(v["instant"])
            require(fixed.tzinfo is not None and fixed.replace(tzinfo=None) == due)
        require(k == shared.Once.key(Reminder(**v)))
    elif key == "repeats":
        require(re.fullmatch("[a-f0-9]{8}", k))
        _check_repeat(v)
    elif key in ("trackers", "bag", "group_projects"):
        # Reuse the checks each list runs on changes from a second computer.
        require(type(v) is dict and "restored" not in v and k.count("|") <= 1 and _plain(v.get("what" if key == "bag" else "name")))
        if key == "bag":
            require(v["weekday"] is None or type(v["weekday"]) is int and 0 <= v["weekday"] <= 6)
            require(k == it._key(v))
        else:
            name = v["name"].lower().replace("|", " ")
            if "|" in k:
                require(_plain(v["list"]))
                if key == "group_projects":
                    name = re.sub(r"^(?:the|a|an) ", "", name)
                name = v["list"].lower().replace("|", " ") + "|" + name
            require(k == name)
        empty = type(it)()
        empty.take_in({k: v}, save=False)
        require(encoded_sorted(empty.shareable().get(k)) == encoded_sorted(v))
    elif key == "routines":
        require(k == trick(v).name)
    elif key == "character":
        require(k == "own" and isinstance(v, dict) and "from_backup" not in v and own_character.tidy(v) == v)
        require(all(type(v[f]) in (int, float) for f in ("pace", "pitch")))
    else:
        raise ValueError


def encoded_sorted(v):
    return json.dumps(v, sort_keys=True, allow_nan=False)


def _portable(rows):
    return {k: {field: x for field, x in v.items() if field != "restored"} for k, v in rows.items()}


def records(key, it):
    """Only the data, never previously given consent, learned prompts, examples or jobs."""
    if key == "facts":
        return {k: {field: v[field] for field in ("text", "at", "until")} for k, v in shared.Facts(it).read().items() if k != "paused"}
    if key == "notes":
        return shared.NoteLines(it).read()
    if key == "my_notes":
        return shared.SpokenNotes(it).read()
    if key == "places":
        return shared.Places(it).read()
    if key == "reminders":
        return _portable(shared.Once(it).read())
    if key == "repeats":
        return {j.id: {k: v for k, v in asdict(j).items() if k in it.SHARED and k not in ("home", "restored")}
                for j in it.items if j.kind in ("alarm", "reminder")}
    if key in ("group_projects", "trackers", "bag"):
        return _portable(it.shareable())
    if key == "routines":
        return {p.name: {"name": p.name, "steps": p.steps, "triggers": p.triggers} for p in it.active()}
    if key == "character":
        return {"own": {k: v for k, v in it.design.items() if k != "from_backup"}} if it.design else {}
    if key == "settings":
        from .config import on_top, read_settings
        mine = on_top(it.cfg.raw, read_settings(it.cfg.folder))
        return {k: v for k in new_pc_settings.HIS_OWN if (v := it._look(mine, k)) is not None}
    raise ValueError


def checked(key, it, rows):
    if not isinstance(rows, dict) or len(rows) > (200 if key in ("repeats", "facts") else pipelines.KEEP_PIPELINES if key == "routines" else MOST):
        raise Trouble("One part of the backup is too large or unreadable.")
    good = {}
    for k, v in rows.items():
        try:
            check(key, it, k, v)
        except (TypeError, AttributeError, KeyError, ValueError, IndexError, OverflowError, pipeline_files.NotThis):
            continue
        good[k] = v
    if key in ("trackers", "group_projects"):
        good = {k: v for k, v in good.items() if "|" not in k or k.partition("|")[0] in good}
    return good, len(rows) - len(good)


def version():
    return (release.installed() or {}).get("version", "source")


def collect(brain, now):
    kinds, left = {}, 0
    for key, it in sources(brain):
        # Check the local inputs too, before a store can follow a symlink or
        # read an unbounded file. Several stores can also be memory-only.
        if path := path_of(key, it):
            try:
                read(path, LIMIT)
            except FileNotFoundError:
                pass
        rows, skipped = checked(key, it, records(key, it))
        if rows:
            kinds[key] = rows
        left += skipped
    if not kinds:
        raise Trouble("I found nothing I can safely back up.")
    name = re.sub(r"[^\w .’'-]", "", new_pc.computer_name())[:60].strip()
    return {"schema": SCHEMA, "jarvis": version(), "computer": name if name and not _private(name) else "Computer",
            "system": "Mac" if IS_MAC else "PC", "at": now.isoformat(timespec="seconds"), "kinds": kinds, "skipped": left}


def inspect(brain, d):
    """Keep compatible records from older or newer versions. Never echo an unknown name."""
    try:
        require(isinstance(d, dict) and type(d["schema"]) is int and 0 <= d["schema"] < 10000)
        require(d["jarvis"] == "source" or len(d["jarvis"]) <= 32 and release.number(d["jarvis"]))
        require(re.fullmatch(r"[\w .’'-]{1,60}", d["computer"]) and d["system"] in ("PC", "Mac"))
        at = _time(d["at"])
        require(isinstance(d["kinds"], dict) and len(d["kinds"]) <= 256)
        require(type(d.get("skipped", 0)) is int and 0 <= d.get("skipped", 0) <= 1_000_000)
    except (ValueError, KeyError, TypeError) as e:
        raise Trouble("That doesn't look like a Jarvis backup.") from e
    supported = dict(sources(brain))
    left, kinds = d.get("skipped", 0), {}
    for key, rows in d["kinds"].items():
        if key not in supported:
            left += 1
            continue
        good, n = checked(key, supported[key], rows)
        left += n
        if good:
            kinds[key] = good
    if not kinds:
        raise Trouble("There is nothing in that backup this version can safely use.")
    here, there = version(), d["jarvis"]
    label = f"{d['computer']} ({d['system']})   •   {at:%d %b %Y, %H:%M}\nJarvis {there}, backup format {d['schema']}"
    if (there, d["schema"]) != (here, SCHEMA):
        different = "a different"
        if d["schema"] != SCHEMA or "source" not in (here, there):
            different = "an older" if (d["schema"], release.number(there)) < (SCHEMA, release.number(here)) else "a newer"
        label += f"\nMade by {different} version. Only compatible entries are available."
    if left:
        label += f"\nLeft out {left} unsupported or private entries or sections."
    return label, kinds
