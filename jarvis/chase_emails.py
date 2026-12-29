"""“Tell me if my teacher hasn't replied by Thursday.”

Only a sent conversation can start a watch. Background work reads metadata and announces, never drafts or
sends. A follow-up lives only in the confirmation callback. Retire the watch on disk before handing it to
Outlook, even if Outlook then times out. No retry of an uncertain send, including after a restart.
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from .actions.outlook import _TITLE
from .actions.pc import NotSent
from .codex_backend import CodexError
from .conversation import shown, unkept
from .headsup import _clock
from .last_moment import Leaving
from .later import read_when, say
from .mail_thread import Sent
from .messages import named, pick
from .reminders import _NUM, _number, tidy
from .replies import DRAFT
from .second_look import Going
from .signing import sign

MOST = 10
OFFLINE = "I couldn't check that email in Outlook."
UNSAVED = "I couldn't save that change on this computer."
GONE = "I'm no longer watching that email."
_THEM = r"(?:he|she|they|him|her|them|anyone|someone|that one)"
_MAIL = r"(?:e ?mail|mail)"
_WHO = r"(?P<who>[\w.' -]{1,55}?)"
_TELL = r"(?:tell me|let me know|remind me|alert me|notify me)"
_ALSO = re.compile(rf" (?:and )?{_TELL}(?: too)? (?:if|when) {_THEM} (?:does|do|replies|reply|answers|answer)(?: too)?$")
_WATCH = re.compile(rf"{_TELL} if {_WHO} (?:hasn'?t|haven'?t|has not|have not|doesn'?t|don'?t|does not|do not) "
                    rf"(?:replied|reply|answered|answer|responded|respond)(?: to me|(?: to)? (?:my|that|the|this) {_MAIL})? (?P<when>.+)")
_WAIT = re.compile(rf"(?:watch|check|wait) for (?:a |an )?(?:{_MAIL} )?reply (?:from {_WHO}|to (?:my|that|the|this) {_MAIL}(?: to (?P<to>.+?))?) (?P<when>(?:by |until |in ).+)")
_LIST = re.compile(rf"who (?:still )?(?:hasn'?t|has not) (?:replied|answered)(?: to (?:me|my {_MAIL}s?))?(?: yet)?|"
                   rf"(?:which|what) {_MAIL}s? (?:are you watching|am i waiting (?:on|for replies to))")
_FOLLOW = re.compile(rf"(?:(?:draft|write|prepare|send)(?: me)? (?:a |an |the |that )?(?:{_MAIL} follow ?up|follow ?up {_MAIL})(?: to (.+))?|follow up on (?:that|the|this) {_MAIL})")
_STOP = re.compile(rf"stop (?:watching|waiting) for (?:(?:a |the )?(?:{_MAIL} )?reply(?: from (.+))?|(?:that|this) {_MAIL}|that one)")


def deadline(words: str, now: datetime) -> datetime | None:
    days = re.fullmatch(rf"in ({_NUM}) days?", words)
    if days:
        n = _number(days[1])
        return now + timedelta(days=n) if 0 < n <= 366 else None
    return read_when(words, now)


@dataclass(frozen=True)
class Watch:
    id: str
    mail: Sent
    due: str
    notify: bool = False
    told: bool = False
    away: bool = False
    offline: bool = False

    @property
    def at(self):
        return datetime.fromisoformat(self.due)


class ChaseEmails:
    def __init__(self, runner, path: Path, draft, notes=None, now=datetime.now, minutes=15, night=("23:00", "07:00")):
        self.runner, self.path, self.draft, self.notes, self.now = runner, path, draft, notes, now
        self.interval, self.night = timedelta(minutes=max(5, minutes)), tuple(map(_clock, night))
        self.quiet = lambda: False
        self.say = None
        self._lock, self._stop = threading.RLock(), threading.Event()
        self._next = datetime.min
        self._last = ""
        self.items = []
        if path.exists():
            try:
                for row in json.loads(path.read_text(encoding="utf-8")):
                    w = Watch(**{**row, "mail": Sent(**row["mail"])})
                    if w.mail.conversation and w.mail.address and w.at > w.mail.at:
                        self.items.append(w)
            except (OSError, TypeError, KeyError, ValueError):
                print("(couldn't read the email watches)")

    @property
    def outlook(self):
        return self.runner.outlook

    def _save(self, items):
        """Commit a change while holding _lock. On a failed write the in-memory list stays as it was."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        with new.open("w", encoding="utf-8") as f:
            json.dump([asdict(w) for w in items], f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        new.replace(self.path)
        self.items = items

    def drop(self, ids):
        with self._lock:
            kept = [w for w in self.items if w.id not in ids]
            if len(kept) == len(self.items):
                return False
            self._save(kept)
            return True

    # ---------- what was asked ----------
    def handle(self, text: str) -> str | None:
        if not re.search(r"repl|answer|respond|mail|watching for that one", text, re.I):
            return None
        t = tidy(text)
        if re.search(r"\b(?:whats ?app|discord|text message)\b", t):
            return None
        if _LIST.fullmatch(t) and ("replied" in t or "mail" in t):
            return self.listing()
        if m := _STOP.fullmatch(t):
            if t.endswith("that one") and not self.items:
                return None
            return self._which(m[1], self._stop_one)
        if m := _FOLLOW.fullmatch(t):
            return self._which(m[1], self._draft)
        also = bool(_ALSO.search(t))
        t = _ALSO.sub("", t)
        if m := _WATCH.fullmatch(t):
            who, words = m["who"], m["when"]
        elif m := _WAIT.fullmatch(t):
            who = m["who"] or m["to"] or "that one"
            words = m["when"]
        else:
            return None
        recent = self.outlook.last_sent() if self.outlook.sent_since(180) else None
        if not re.search(r"\b(?:repl(?:y|ied)|e ?mail|mail)\b", t) and not recent:
            return None
        if not (due := deadline(words, self.now())):
            def at_time(words):
                if at := deadline(tidy(words), self.now()):
                    return lambda: self._find(who, at, also, recent)
            return self._question("When should I check for the email reply?", at_time)
        return self._find(who, due, also, recent)

    def _question(self, question, answer):
        """Only a generic question goes into the pending action (which can reach a planner and the log)."""
        asked = self.runner._ask(question, None)
        self.runner.pending.answer, self.runner.pending.needs = answer, True
        return asked

    def _choose(self, choices, go):
        if len(choices) == 1:
            return go(choices[0])
        labels = [f"{m.label}, {m.address}" for m in choices[:5]]

        def answer(words):
            if len(choices) > len(labels) and tidy(words) in ("next", "next ones", "more"):
                return lambda: self._choose(choices[len(labels):], go)
            number = re.fullmatch(r"(?:number )?([1-5])", tidy(words))
            i = int(number[1]) - 1 if number else pick(words, labels)
            if i is not None and i < len(labels):
                return lambda: go(choices[i])
        names = "; ".join(f"{i}. {label}" for i, label in enumerate(labels, 1))
        more = " Say “next” to hear more." if len(choices) > len(labels) else ""
        return unkept(names) + "." + more + " " + self._question("Which email do you mean?", answer)

    def _find(self, who, due, notify, recent):
        try:
            sent = self.outlook.sent_mail()
        except Exception:
            return OFFLINE + " I haven't started a watch."
        if re.fullmatch(_THEM, who) and recent:
            at = recent.at if isinstance(recent.at, datetime) else datetime.fromtimestamp(recent.at)
            close = [m for m in sent if abs((m.at - at).total_seconds()) < 120
                     and m.subject.casefold() == recent.subject.casefold()
                     and any(named(m.who, n) or m.address.casefold() == n.casefold() for n in re.split(r"; | and ", recent.to))]
            if not close or getattr(recent, "state", "sent") != "sent":
                return "I can't verify the email I just sent in Sent Items yet. I haven't started a watch."
            found = close
        else:
            name = _TITLE.sub("", who.removeprefix("my "))
            names = [name]
            if name.endswith("teacher") and self.notes:
                from .notes import extract_names

                teachers = False
                for line in self.notes.text().splitlines():
                    if line.startswith("#"):
                        teachers = "teachers" in line.lower()
                    if named(line + (" teacher" if teachers else ""), name):
                        names.extend(_TITLE.sub("", n) for n in extract_names(line))
            found = [m for m in sent if any(named(m.who, n) or named(m.address.split("@")[0].replace(".", " "), n) for n in names)]
            if not found:
                def answer(words):
                    if re.fullmatch(r"[\w .'-]{2,50}", words) and tidy(words) not in ("yes", "no", "cancel"):
                        return lambda: self._find(tidy(words), due, notify, None)
                return "I couldn't match that to a recent sent email. " + self._question("What name is on it?", answer)
        return self._choose(found, lambda m: self._start(m, due, notify))

    def _start(self, mail, due, notify):
        watch = Watch(uuid.uuid4().hex, mail, due.isoformat(), notify)
        with self._lock:
            same = next((w for w in self.items if w.mail.conversation == mail.conversation and w.mail.address == mail.address), None)
            if same:
                self._last = same.id
                if notify and not same.notify:
                    try:
                        self._save([replace(w, notify=True) if w is same else w for w in self.items])
                    except OSError:
                        return UNSAVED
                    return "I'll also tell you when they reply to " + unkept(same.mail.label) + "."
                return "I'm already watching " + unkept(same.mail.label) + "."
            if len(self.items) >= MOST:
                return f"I'm already watching {MOST} emails. Stop one first."
            try:
                self._save([*self.items, watch])
            except OSError:
                return UNSAVED
            self._last = watch.id
        return f"I'll check for a reply to {unkept(mail.label)} {say(due, self.now())}." + (" I'll tell you if they reply, too." if notify else "")

    def _which(self, who, go):
        items = self.items
        if who:
            items = [w for w in items if named(w.mail.who, who)]
        elif self._last:
            items = [w for w in items if w.id == self._last] or items
        if not items:
            return "I haven't got a matching email watch."
        return self._choose([w.mail for w in items], lambda m: go(next(w for w in items if w.mail == m)))

    def _stop_one(self, w):
        def stop():
            try:
                return "I've stopped watching that email." if self.drop({w.id}) else GONE
            except OSError:
                return UNSAVED
        return unkept(w.mail.label) + ". " + self.runner._ask("Stop watching that email for a reply?", stop, themselves=True)

    # ---------- reading, never sending ----------
    def _read(self, items):
        try:
            answers = self.outlook.mail_responses([w.mail for w in items])
            if len(answers) == len(items):
                return answers
        except Exception:
            pass
        return ["unknown"] * len(items)

    def _quiet(self):
        t, (a, b) = self.now().time(), self.night
        return (a <= t or t < b if a > b else a <= t < b) or self.quiet() or self._stop.is_set()

    def listing(self):
        if not self.items:
            return "I'm not waiting for any email replies."
        return self._update(self.items, asked=True)

    def _update(self, items, asked=False):
        answers = self._read(items)
        now = self.now()
        if not asked:
            # Including after sleep, or after a game or screen share, check once more just before speaking.
            if any((not w.told and w.at <= now) or (w.notify and a == "reply") for w, a in zip(items, answers)):
                if self._quiet():
                    return
                fresh = self._read(items)
                # A reply already seen can be filed away between looks. Never downgrade it to silence.
                answers = [a if a in ("reply", "another") or (a == "automatic" and b == "waiting") else b
                           for a, b in zip(answers, fresh)]
            if self._quiet():
                return
        lines, mentioned = [], []
        with self._lock:
            changed = list(self.items)
            for w, answer in zip(items, answers):
                if w not in changed:  # stopped, deleted or handled by another check
                    continue
                new = replace(w, away=w.away or answer == "automatic", offline=False)
                label = unkept(w.mail.label)
                line = ""
                if answer in ("reply", "another"):
                    new = None
                    if answer == "another":
                        line = f"You've already written again on {label}. I've stopped watching it."
                    elif asked or w.notify:
                        line = f"A reply has arrived for {label}."
                elif answer not in ("waiting", "automatic"):
                    if asked or (w.at <= now and not w.offline and not w.told):
                        line = f"I couldn't check for a reply to {label}. I'll try again later."
                        new = replace(new, offline=True)
                    else:
                        new = w
                elif asked or (not w.told and w.at <= now):
                    line = f"No reply yet to {label}."
                    if new.away:
                        line += " There was an automatic answer, which I haven't counted."
                    if w.at > now:
                        line += f" I'll check again {say(w.at, now)}."
                    else:
                        line += " Say “draft the email follow-up” for a short reply in that conversation."
                        new = replace(new, told=True)
                if line:
                    lines.append(line)
                    if new:
                        mentioned.append(w.id)
                if new is None:
                    changed.remove(w)
                else:
                    changed[changed.index(w)] = new
            if changed != self.items:
                try:
                    self._save(changed)
                except OSError:
                    return UNSAVED if asked else None
            if lines:
                self._last = mentioned[0] if len(mentioned) == 1 else ""
        if asked:
            return " ".join(lines) or "I'm not waiting for any email replies."
        if lines:
            self.say(" ".join(lines))

    def tick(self):
        now, items = self.now(), self.items
        if not items or self._quiet():
            return
        if now < self._next and not any(w.at <= now and not (w.told or w.offline) for w in items):
            return
        self._next = now + self.interval
        self._update(items)

    def run(self):
        def watch():
            while not self._stop.wait(20):
                try:
                    self.tick()
                except Exception as e:
                    print(f"(checking for email replies: {e.__class__.__name__})")
        threading.Thread(target=watch, name="email replies", daemon=True).start()

    def close(self):
        self._stop.set()

    # ---------- the separate, one-use permission to send ----------
    def _check(self, w):
        if self._stop.is_set() or not any(i.id == w.id for i in self.items):
            return GONE
        answer, = self._read([w])
        if answer in ("waiting", "automatic"):
            return ""
        if answer in ("reply", "another"):
            try:
                if not self.drop({w.id}):
                    return GONE
            except OSError:
                return UNSAVED
            return "They've replied." if answer == "reply" else "You've already written again."
        return OFFLINE

    def _draft(self, w):
        if why := self._check(w):
            return why + " Nothing sent."
        # No mail or recipient data in the model prompt. Use the user's writing preferences and usual signature.
        body = "Hi,\n\nJust following up on my last email. Could you let me know when you get a chance?\n\nThanks,"
        prompt = ("Write a brief, polite email in the user's own style, asking if they had a chance to look at the previous "
                  "email. No names, placeholders, dates, new facts, promises or links. Include a greeting and sign-off, "
                  "without a signature. Return JSON with draft (the email only) and need (empty).")
        try:
            words = json.loads(self.draft(self.runner.taste.about() + prompt, DRAFT))
            if not words["need"] and isinstance(words["draft"], str) and 0 < len(words["draft"].strip()) <= 350:
                body = shown(words["draft"]).strip()
        except (ValueError, TypeError, KeyError, OSError, CodexError):
            pass
        signer = self.runner.signer
        body = sign(body, (signer.notes and signer.notes.signature()) or signer.real_name)
        m = w.mail
        readback = f"To {m.who} at {m.address}, subject {m.reply_subject}. It says “{body}”"
        question = "Shall I send that email follow-up?"
        asked = self.runner._ask(question, lambda: self._send(w, body), about="A follow-up in the original email conversation.",
                                 sending=True, leaving=lambda: Leaving(app="email"),
                                 going=Going("email", (m.who, m.address), body, m.reply_subject))
        self.runner.bind_message()
        self.runner.pending.question = question  # even a second-look warning can include words from the email
        return unkept(f"{readback} {asked.removesuffix(question)}".rstrip()) + " " + question

    def _send(self, w, body):
        if why := self._check(w):
            return why + " Nothing sent."
        try:
            if not self.drop({w.id}):  # durable before Send, including across duplicate confirmations
                return GONE + " Nothing sent."
        except OSError:
            return UNSAVED + " Nothing sent."
        try:
            state = self.outlook.follow_up(w.mail, body)
        except NotSent:
            return "I couldn't verify and send the follow-up. I won't try again."
        except Exception:
            state = "unknown"
        if state == "sent":
            return "Sent the follow-up in that conversation."
        return "I can't confirm the follow-up went. Check Sent Items and the Outbox. I won't try again."


def make_chase_emails(cfg, runner, services, notes):
    def draft(prompt, schema):
        route = cfg.routes["chat"]
        return services.ask(route, services.choose(route)[0], prompt, sandbox="read-only", output_schema=schema, no_tools=True).text

    c = cfg.raw.get("chase_emails") or {}
    if not c.get("enabled", True) or not getattr(runner, "outlook", None):
        return None
    quiet = cfg.raw.get("headsup") or {}
    return ChaseEmails(runner, cfg.path(cfg.codex.get("workspace", "./workspace")) / ".jarvis_chase_emails.json",
                       draft, notes, minutes=c.get("check_minutes", 15),
                       night=(quiet.get("quiet_from", "23:00"), quiet.get("quiet_until", "07:00")))
