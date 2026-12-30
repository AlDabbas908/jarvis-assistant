"""Forget a confirmed set of exchanges. Never replay, undo or delete an action.

Select once, before the question. Keep the cut-off fixed even if time passes
before the answer. Work through the owners of the live data, not a recursive
search-and-replace over the user's folders.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from .convlog import FORGOTTEN
from .memory import Memory
from .messages import _fingerprint
from .personality import normalize
from .reminders import say_length


JUST_NOW = 600


def note_ids(brain, group):
    """Use the existing shared-memory line ids. The undo snapshot doesn't survive a restart."""
    from .shared import NoteLines, _key

    def keys(lines):
        return {_key(h.lower(), line) for _, h, line in NoteLines.lines("\n".join(lines))}

    added = set()
    for deed in reversed(getattr(brain.deeds, "items", [])):
        if deed.group == group and not deed.alone and (deed.how or {}).get("do") == "note":
            added.update(keys(deed.how["now"]) - keys(deed.how["was"]))
    return sorted(added)


def _stamp(value):
    try:
        return datetime.fromisoformat(value).timestamp() if isinstance(value, str) else float(value)
    except (TypeError, ValueError, OSError, OverflowError):
        return 0


def _rows(log, since, until):
    if not log.enabled:
        return
    for day, _, path in reversed(log._files()):
        if since and day < datetime.fromtimestamp(since).date():
            break
        for line in reversed(path.read_text(encoding="utf-8", errors="replace").splitlines()):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if (isinstance(e, dict) and e.get("event") == "exchange" and e.get("source") != "schedule"
                    and e.get("text") and e["text"] != FORGOTTEN and since <= _stamp(e.get("ts")) <= until):
                yield e
                if not since:
                    return


def select(brain, seconds):
    now = time.time()
    since = now - seconds if seconds else 0
    rows = list(_rows(brain.log, since, now))
    recent = [(at, said, answer) for at, said, answer in brain.history.timed()
              if at and at >= since and said and not said.startswith("(")]
    if not rows and recent:
        rows = [dict(ts=at, text=said, reply=answer, **brain.history._links.get(at, {}))
                for at, said, answer in (recent if seconds else recent[-1:])]
    if not rows:
        return None
    until = now
    if not seconds:
        last = rows[0]
        said = _stamp(last["ts"])
        since = _stamp(last.get("started")) or said
        if recent and recent[-1][1] == last["text"]:
            since, said = min(since, recent[-1][0]), max(said, recent[-1][0])
        if not 0 <= now - said <= JUST_NOW or since <= 0:
            return None  # "this" is what was just said, never something from hours ago
        until = min(now, said + 30)  # what came of it, and not what was done since
    pictures = set()
    if brain.rewind:
        offset = brain.rewind.clock() - now
        pictures = {f.id for f in brain.rewind.hour.now() if f.until >= since + offset and f.at <= until + offset}
    return Selection(brain, rows, since, until, seconds, pictures)


@dataclass
class Selection:
    brain: object
    rows: list
    since: float
    until: float
    seconds: float
    pictures: set[int]

    @property
    def question(self):
        n = len(self.rows)
        when = f" in the last {say_length(timedelta(seconds=self.seconds))}" if self.seconds else ""
        return (f"That's {n} request{'s' if n != 1 else ''} and {'their answers' if n != 1 else 'its answer'}{when}. "
                "I'll remove the conversation and what I learned from it, including shared memories"
                + (", and the pictures of your screen since then. " if self.pictures else ". ") +
                "Your reminders, files and messages stay.")

    def during(self, at):
        return self.since <= _stamp(at) <= self.until

    def erase(self):
        b = self.brain
        self.words = [str(e[k]) for e in self.rows for k in ("text", "reply", "original", "misheard", "plainly", "retry_of") if e.get(k)]
        self.exact = {normalize(w) for w in self.words if normalize(w)}
        # Exact phrases from selected records for drafts and recovery copies.
        self.removed = {s[k] for e in self.rows for s in (e.get("steps") or []) if isinstance(s, dict)
                        for k in ("text", "body", "subject", "request") if isinstance(s.get(k), str)}
        self.learned = Memory._concerning([w for w in self.words if len(w.split()) >= 3])
        # A partial failure is reported. Other independent stores must still be cleared.
        failed = []
        for step in (self.logs, self.deeds, self.memory, self.diary, self.preferences, self.habits, self.routines,
                     self.recent, self.screens, self.sync, self.copies):
            try:
                step()
            except Exception:
                failed.append(step.__name__)
        b.record.revision += 1
        if b.phone:
            b.phone.stir()
        if failed:
            return "I couldn't verify everything was forgotten. Please check " + ", ".join(failed) + "."
        return "I've forgotten that talk. Your reminders, files and messages are unchanged."

    def matches(self, text):
        words = normalize(str(text))
        return bool(words and (words in self.exact or any(len(w) >= 10 and w in words for w in self.exact)))

    def logs(self):
        if not self.brain.log.enabled:
            return
        wanted = {(e.get("session"), e["ts"]) for e in self.rows}

        def part(e):
            if e.get("text") == FORGOTTEN or e.get("source") == "schedule":
                return False
            if e.get("event") == "exchange":
                return (e.get("session"), e.get("ts")) in wanted
            if e.get("event") == "heard":
                # The microphone row precedes the start of an exchange.
                return (self.since - 5 <= _stamp(e.get("ts")) <= self.until and
                        (self.during(e.get("ts")) or any(self.matches(e.get(k, "")) for k in ("text", "misheard", "english"))))
            return self.during(e.get("ts")) and any(k in e for k in
                       ("text", "reply", "steps", "error", "traceback", "said", "request", "prompt", "why", "triggers", "habits"))
        self.brain.log.scrub(part, details=True)

    def deeds(self):
        from .shared import NoteLines

        b, groups = self.brain, {e["group"] for e in self.rows if e.get("group")}
        added = {k for e in self.rows for k in e.get("note_ids", [])}
        with b.deeds._lock:
            for group in groups:
                added.update(note_ids(b, group))
            if b.notes and added:
                notes = NoteLines(b.notes)
                current = notes.read()
                if current is None:
                    raise OSError
                gone = added.intersection(current)
                self.removed.update(current[k]["line"] for k in gone)
                if gone:
                    notes.write(dict.fromkeys(gone))
            keep = []
            for d in reversed(b.deeds.items):
                selected = d.group in groups or self.during(d.at)
                how = d.how or {}
                if selected and not d.alone and not d.private:
                    self.removed.add(d.did)
                    if how.get("do") == "reminders":
                        d.private, d.did, d.back = True, "set a reminder", ""
                        keep.append(d)
                    continue
                if how.get("do") == "note" and any(line.strip() in self.removed for line in how["was"] + how["now"]):
                    continue
                keep.append(d)
            b.deeds.items = list(reversed(keep))
            b.deeds._last_undone, b.deeds.card = None, None
            b.deeds._save()
        if b.notes:
            b.notes._before = None
            b.notes.text()

    def memory(self):
        m = self.brain.memory
        if not m:
            return
        ids = {r["memory_item"] for r in self.rows if r.get("memory_item")}
        with m._lock:
            # The learner rechecks source ids under this lock before accepting a result.
            # For a log written before source ids, match only the newest occurrence per turn.
            for row in self.rows:
                if not row.get("memory_item"):
                    match = next((w for w in reversed(m.waiting) if w["id"] not in ids
                                  and normalize(w["text"]) == normalize(row["text"])), None)
                    if match:
                        ids.add(match["id"])
            self.removed.update(w["text"] for w in m.waiting if w["id"] in ids)
            m.waiting = [w for w in m.waiting if w["id"] not in ids]
            gone = [f for f in m.facts if f.item in ids or self.during(f.at) and (self.matches(f.text) or self.learned(f.text))]
            self.removed.update(f.text for f in gone)
            m.facts = [f for f in m.facts if f not in gone]
            m.moved_on()
            m.card = None
            m._save()
            # This owner normally tolerates an unwritable disk so a conversation can continue.
            # Here a failed write means we mustn't claim success.
            if (ids or gone) and m.path and m.path.is_file():
                saved = json.loads(m.path.read_text(encoding="utf-8"))
                if any(w["id"] in ids for w in saved.get("waiting", [])) or any(
                        f.get("item") in ids or any(f["text"] == g.text and f["at"] == g.at for g in gone)
                        for f in saved.get("facts", [])):
                    raise OSError

    def diary(self):
        d = self.brain.diary
        if d:
            with d._lock:
                d._changes += 1  # invalidate a summary being written from the old log
                days = {datetime.fromtimestamp(_stamp(row["ts"])).date() for row in self.rows}
                changed = set()
                for key, entry in list(d.kept.items()):
                    own = "|own|" in key
                    if _stamp(entry["at"]) < int(self.since) or own and _stamp(entry["at"]) > self.until:
                        continue
                    if not own and d._day_of(key) not in days:
                        continue
                    gone = [line for line in entry["lines"] if self.matches(line) or self.learned(line)]
                    if gone:
                        changed.add(key.partition("|")[0])
                        self.removed.update(gone)
                        entry["lines"] = [line for line in entry["lines"] if line not in gone]
                        if not entry["lines"]:
                            del d.kept[key]
                if changed:
                    d._leave(changed, "shut")
                d.card = d._question = None

    def preferences(self):
        c, t = self.brain.corrections, self.brain.taste
        if c:
            with c._lock:
                corrections = [x for x in c.items if self.during(x.at)]
                self.removed.update(word for x in corrections for word in (x.will, x.said))
                c.remove([x.id for x in corrections])
                c._dropped, c._rest, c._question, c._asked, c.card = [], [], None, "", None
        if t:
            with t._lock:
                tastes = [x for x in t.items if self.during(x.at)]
                self.removed.update(x.text for x in tastes)
                waiting = [w for w in t.waiting if self.during(w["at"])]
                self.removed.update(w[k] for w in waiting for k in ("before", "after", "said"))
                t.remove([x.id for x in tastes] + [w["id"] for w in waiting])
                if t._draft and (self.during(t._draft["at"]) or self.matches(t._draft["text"])):
                    t._draft = None
                t.files = [f for f in t.files if not self.during(f["at"])]
                t._save()
        pc = getattr(self.brain.actions, "pc", None)
        if isinstance(apps := getattr(pc, "_heard_as", None), dict):
            from .known import _drop_heard, _id

            ids = {key for row in self.rows for key in row.get("heard_apps", [])}
            gone = [_id("app", k) for k, v in apps.items() if _id("app", k, v) in ids]
            if gone:
                _drop_heard(self.brain, gone)
        names = self.brain.heard_names
        if names:
            for e in self.rows:
                for heard, meant in (e.get("learned_name") or {}).items():
                    if names.learned.get(heard) == meant:
                        self.removed.update((heard, meant))
                        del names.learned[heard]
            names._recent.clear()
            names.just_learned.clear()
            names._save()

    def habits(self):
        h = self.brain.habits
        if not h:
            return
        with h._lock:
            for k, v in list(h.things.items()):
                if v["kind"] == "ask":
                    v["at"] = [at for at in v["at"] if not (self.during(at)
                               or self.matches(v["name"]) and int(self.since) <= _stamp(at) <= self.until)]
                    if not v["at"]:
                        self.removed.update((k, v["name"]))
                        h.things.pop(k)
                        h._seen.pop(k, None)
            h._ripe = h._open = None
            h._save()

    def routines(self):
        p = self.brain.pipelines
        if not p:
            return
        with p._lock:
            def kept(examples):
                # Examples are ordered but have no timestamp. Remove one newest
                # matching occurrence per selected exchange, including redrafts.
                left = list(examples)
                for row in self.rows:
                    asked = normalize(row["text"])
                    for i in reversed(range(len(left))):
                        e = left[i]
                        if any(asked == normalize(t) for t in [e["request"], *e.get("corrections", [])]):
                            left.pop(i)
                            break
                return left

            p.last = p.waiting = p._email = None
            p.watching = {k: rest for k, examples in p.watching.items() if (rest := kept(examples))}
            for routine in list(p.items):
                examples = kept(routine.examples)
                if len(examples) != len(routine.examples) and not routine.taught:
                    # Automatic triggers, steps and preferences can paraphrase the example.
                    p.items.remove(routine)
                    if examples:
                        p.watching[routine.kind] = examples
                else:
                    routine.examples = examples
            p.news.clear()
            p._save()

    def recent(self):
        from .known import forget_file_choices

        b = self.brain
        b.history.remove_since(self.since, self.until)
        forget_file_choices(b)
        for keeper in ("what_colour", "what_heard", "ways", "compare_documents", "lab_results", "show_first", "recheck", "went_wrong"):
            owner = getattr(b, keeper, None)
            if not owner:
                continue
            if keeper in ("recheck", "went_wrong"):
                owner.last = None
            else:
                getattr(owner, {"what_heard": "forget_turn", "show_first": "clear"}.get(keeper, "forget"))()
        if b.stage:
            b.stage.forget_cards()
            b.stage.request = ""
            if b.stage.task and self.matches(b.stage.task.get("title")):
                b.stage.task["title"] = "A job"
        b.always_allow.request = ""
        b.always_allow._asks.clear()
        if b.files:
            b.files.log = {}
        if b.reminders:
            b.reminders._for, b.reminders._waiting = None, ""
        if offline := getattr(b, "offline_later", None):
            offline.offer = None  # what was only offered. One kept on purpose stays, like a reminder
        b.left = None
        b._steps_run.clear()
        b._in_full = (None, "")
        b._ahead = b._failed_change = b.failed = None
        if b.cache:
            b.cache.forget(self.matches)
        if b.actions:
            a = b.actions
            a.last_draft, a.drafted_at, a.changing, a.changed_from = "", 0, None, None
            a.heard, a.trace, a.rewording, a.lapsed = "", [], "", None
            a._just_missed = None
            if m := getattr(a, "messages", None):
                # Enough to ask before the same one goes twice. No words, so none can go to somebody else.
                m._can_redirect = False
                m._gone = [(at, to, _fingerprint(words) if isinstance(words, str) else words, got) for at, to, words, got in m._gone]
        faults = getattr(getattr(b, "fixes", None), "faults", None)
        if faults:
            with faults._lock:
                gone = [f for f in faults.items if int(self.since) <= _stamp(f.get("first")) <= _stamp(f.get("last")) <= self.until
                        and (f.get("doing") in ("answering you", "listening to you") or f.get("doing", "").startswith("a step called"))]
                if gone:
                    faults.items = [f for f in faults.items if f not in gone]
                    faults.save()
        if b.suggestions:
            s = b.suggestions
            s._recent.clear()
            s._troubles.clear()
            s.offer = None
            if hasattr(s, "_held"):
                s._held = None
        if b.doing and self.matches((b.doing.before.get("now") or {}).get("text", "")):
            with b.doing._lock:
                b.doing.before.pop("now", None)
                b.doing.said = ""
                b.doing._written = None
                b.doing._write()
        if b.dictation and b.dictation.past:
            b.dictation.past.drop(self.matches)
        if b.copied:
            b.copied.drop(self.matches)
        if b.had_open:
            b.had_open.drop(self.matches)

    def screens(self):
        b = self.brain
        b.record.clear_audio()
        if b.rewind and self.pictures:
            b.rewind.forget(lambda f: f.id in self.pictures)
        if b.missed:
            with b.missed._lock:
                b.missed.minute.clear()
                b.missed.told = b.missed._play = b.missed.card = None
        if b.phone:
            b.phone.said = [line for line in b.phone.said if not self.during(line.get("at")) and not self.matches(line.get("text"))]
            b.phone.button._voices.clear()
            b.phone.outbox.forget()
        if b.known and b.known.show:
            b.known.show("forget", "")
        if b.record.bus:
            bus = b.record.bus
            if hasattr(bus, "log"):
                bus.log.clear()
            bus.publish("known", do="forget", about="")

    def sync(self):
        # A queued conversation handoff can include several recent exchanges.
        # Drop it as a unit through its owner so no partial handoff is used.
        other = self.brain.other
        if other and hasattr(other, "_out"):
            with other._write:
                waiting = list(other._out.items())
            for key, pending in waiting:
                body = json.loads(pending["body"])
                if body.get("kind") == "come" and any(self.matches(t) for pair in body.get("talk", []) for t in pair):
                    other._drop(key)
        if shared := getattr(self.brain, "shared", None):
            for name in ("facts", "corrections", "diary", "taste", "notes"):
                shared.forgot(name)
            # Replace our own outgoing copy now even when the peer is asleep.
            with shared._guard:
                if shared.link and (path := shared.folder / f"{shared.me}.json").is_file():
                    if not shared._put(path, {"records": shared.records}):
                        raise OSError

    def copies(self):
        from .talk_copies import clean

        clean(self)
