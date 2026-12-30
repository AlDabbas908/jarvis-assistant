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
import time
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from .actions.outlook import _TITLE
from .actions.pc import NotSent
from .actions.yes_no import confirm_reply
from .codex_backend import CodexError
from .conversation import shown, unkept
from .headsup import _clock
from .last_moment import Leaving
from .later import read_when, say
from .mail_thread import Sent
from .messages import named, pick
from .page_lines import flat
from .reminders import _NUM, _number, tidy
from .replies import DRAFT
from .second_look import Concern, Going
from .signing import sign

MOST = 10
_FILE_LOCK = threading.RLock()  # the supervisor excludes other processes, this covers overlapping instances
OFFLINE = "I couldn't check that email in Outlook."
UNSAVED = "I couldn't save that change on this computer."
GONE = "I'm no longer watching that email."
PRIVATE = "I'll leave your email private for now."
SEND = "Shall I send that email follow-up?"
STOP = "Stop watching that email for a reply?"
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


def _literal(text):
    """A control character, markup or a shortened link can change what the user hears."""
    from .brain import clean_for_speech

    return (not re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\ue000-\uf8ff]", text)
            and flat(text) == clean_for_speech(text) == " ".join(text.split()))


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
        self._lock, self._stop = _FILE_LOCK, threading.Event()
        self._next = datetime.min
        self._last = ""
        self.read_back_at = 0.0
        self.items = []
        self._saved = None
        if path.exists():
            try:
                self._saved = path.read_bytes()
                rows = json.loads(self._saved)
                if not isinstance(rows, list) or len(rows) > MOST:
                    raise ValueError
                for row in rows:
                    w = Watch(**{**row, "mail": Sent(**row["mail"])})
                    if (not all(isinstance(x, str) for x in (w.id, *vars(w.mail).values()))
                            or not all(isinstance(x, bool) for x in (w.notify, w.told, w.away, w.offline))
                            or not (w.id and w.mail.conversation and w.mail.address)
                            or w.at.tzinfo or w.mail.at.tzinfo or w.at <= w.mail.at
                            or any(i.id == w.id or self._same(i, w.mail) for i in self.items)):
                        raise ValueError
                    self.items.append(w)
            except (OSError, TypeError, KeyError, ValueError):
                self.items.clear()
                print("(couldn't read the email watches)")

    @property
    def outlook(self):
        return self.runner.outlook

    def _save(self, items):
        """Commit a change while holding _lock. On a failed write the in-memory list stays as it was."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if (self.path.read_bytes() if self.path.exists() else None) != self._saved:
            raise OSError("The saved watches changed. Restart to check them again.")
        new = self.path.with_suffix(".new")
        data = json.dumps([asdict(w) for w in items], ensure_ascii=False).encode("utf-8")
        try:
            with new.open("wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            new.replace(self.path)
        except OSError:
            new.unlink(missing_ok=True)
            raise
        self.items, self._saved = items, data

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

    def _choose(self, choices, go, *, more=False):
        if self._covered():
            return PRIVATE
        if len(choices) == 1 and not more:
            return go(choices[0])
        labels = [f"{m.label}, {flat(m.address)}" for m in choices[:5]]

        def answer(words):
            if len(choices) > len(labels) and tidy(words) in ("next", "next ones", "more"):
                return lambda: self._choose(choices[len(labels):], go, more=True)
            if confirm_reply(words, sending=True) in ("yes", "no") or tidy(words) in ("cancel", "next", "next ones", "more"):
                return None
            number = re.fullmatch(r"(?:number )?([1-5])", tidy(words))
            i = int(number[1]) - 1 if number else pick(words, labels)
            if i is not None and i < len(labels):
                return lambda: go(choices[i])
        names = "; ".join(f"{i}. {label}" for i, label in enumerate(labels, 1))
        more = " Say “next” to hear more." if len(choices) > len(labels) else ""
        return unkept(names) + "." + more + " " + self._question("Which email do you mean?", answer)

    def _covered(self):
        brain = self.runner.brain
        return (getattr(getattr(brain, "screen_share", None), "on", False)
                or getattr(getattr(brain, "show_off", None), "covered", False))

    def _find(self, who, due, notify, recent):
        if self._covered():
            return PRIVATE
        try:
            sent = self.outlook.sent_mail()
        except Exception:
            if getattr(self.outlook, "apple_mail", None):
                return "I can't watch for replies in Mail. I haven't started a watch."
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

    @staticmethod
    def _same(w, mail):
        return w.mail.conversation == mail.conversation and w.mail.address.lower() == mail.address.lower()

    def _start(self, mail, due, notify):
        if mail.at.tzinfo or mail.at >= due or not (mail.conversation and mail.address):
            return "I can't verify that sent email and deadline. I haven't started a watch."
        watch = Watch(uuid.uuid4().hex, mail, due.isoformat(), notify)
        with self._lock:
            same = next((w for w in self.items if self._same(w, mail)), None)
            if same:
                if same.mail != mail:
                    return "I'm watching another email in that conversation. I haven't started a new watch."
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
            items = [w for w in items if w.id == self._last]
        if not items:
            return "I haven't got a matching email watch."
        return self._choose([w.mail for w in items], lambda m: go(next(w for w in items if w.mail == m)))

    def _confirm(self, question, action, **kwargs):
        """An answer belongs to this read-back, on the channel where it was heard."""
        runner = self.runner
        source = runner.last_moment.source
        page = getattr(getattr(runner.brain, "away_speaker", None), "page_mark", None)
        start, clock = self.now(), time.monotonic()
        self.read_back_at = clock
        agreed = False

        def heard(words):
            nonlocal agreed
            agreed = (confirm_reply(words, pending.sending, question) == "yes"
                      and not re.search(r"\b(?:message|text|whats ?app|discord)\b", tidy(words)))

        def valid():
            brain = runner.brain
            speaker = getattr(brain, "away_speaker", None)
            return not (pending.parked or self._stop.is_set() or self._covered()
                    or source not in ("", "voice", "typed", "phone", "computer") or runner.last_moment.source != source
                    or page != getattr(speaker, "page_mark", None) or getattr(speaker, "gone", False)
                    or getattr(speaker, "requested_at", time.monotonic()) < self.read_back_at
                    or brain and (brain.on_schedule or brain.perhaps_not_me)
                    or source == "typed" and brain and brain.always_allow._not_from()
                    or not 0 <= (self.now() - start).total_seconds() <= runner.confirm_seconds
                    or time.monotonic() - clock > runner.confirm_seconds)

        def confirmed():
            nonlocal agreed
            with self._lock:
                accepted, agreed = agreed, False
            if not accepted or not valid():
                return "I couldn't confirm that answer. Nothing changed or sent."
            return action(valid)

        asked = runner._ask(question, confirmed, **kwargs)
        pending = runner.pending
        pending.adjust = heard
        return asked

    def _stop_one(self, w):
        def stop(valid):
            try:
                return "I've stopped watching that email." if self.drop({w.id}) else GONE
            except OSError:
                return UNSAVED
        return unkept(w.mail.label) + ". " + self._confirm(STOP, stop, themselves=True)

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
        return (a <= t or t < b if a > b else a <= t < b) or self.quiet() or self._stop.is_set() or self._covered()

    def listing(self):
        if self._covered():
            return PRIVATE
        if not self.items:
            return "I'm not waiting for any email replies."
        return self._update(self.items, asked=True)

    def _update(self, items, asked=False):
        answers = self._read(items)
        if self._covered():
            return PRIVATE if asked else None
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
                        new = replace(new, offline=w.at <= now)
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
        if now < self._next <= now + self.interval and not any(w.at <= now and not (w.told or w.offline) for w in items):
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
        if self._stop.is_set() or not any(i.id == w.id and i.mail == w.mail for i in self.items):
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
                if _literal(words["draft"]):
                    body = words["draft"].strip()
        except (ValueError, TypeError, KeyError, OSError, CodexError):
            pass
        signer = self.runner.signer
        body = sign(body, (signer.notes and signer.notes.signature()) or signer.real_name)
        m = w.mail
        if (not re.fullmatch(r"[^\s<>;,@]+@[^\s<>;,@]+", m.address)
                or any("\n" in x or not _literal(x) for x in (m.who, m.address, m.reply_subject))
                or " ".join(shown(m.subject).split()) != " ".join(re.sub(r"[\ue000-\ue003]", " ", m.subject).split())
                or not _literal(body)):
            return "I can't read this follow-up back exactly. Nothing sent."
        readback = f"To {m.who} at {m.address}, subject {m.reply_subject}. It says “{body}”"
        if self._covered():
            return PRIVATE
        question = SEND
        asked = self._confirm(question, lambda valid: self._send(w, body, valid), about="A follow-up in the original email conversation.",
                                 sending=True, leaving=lambda: Leaving(app="email"),
                                 going=Going("email", (m.who, m.address), body, m.reply_subject))
        self.runner.bind_message()
        pending = self.runner.pending
        pending.question = question
        if pending.concerns:  # _pointed_out forwards warnings to the planner on "yes, but..."
            pending.concerns = [Concern("A private warning about the follow-up.", ("follow-up", w.id))]
        return unkept(f"{readback} {asked.removesuffix(question)}".rstrip()) + " " + question

    def _send(self, w, body, valid):
        if why := self._check(w):
            return why + " Nothing sent."
        try:
            with self._lock:  # the mailbox check can outlive a stop, shutdown or replacement
                if not valid():
                    return "I couldn't confirm that answer. Nothing sent."
                if not any(i.id == w.id and i.mail == w.mail for i in self.items) or not self.drop({w.id}):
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
