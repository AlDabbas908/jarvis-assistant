"""One private newsletter card. Only its current, explicitly approved selection may run."""
from __future__ import annotations

import re
import threading
import time
from datetime import datetime

from . import unsubscribe_headers as headers
from .actions.yes_no import confirm_reply
from .conversation import unkept
from .personality import normalize
from .unsubscribe import DAYS, MOST, _key, _pages, scan
from .unsubscribe_history import history

QUICK = 0.5
WEEK = 7 * 86400
ABOUT = "the newsletters on the unsubscribe card"
_EDIT = re.compile(r"(not|except|leave out|skip|keep|remove|untick|tick|include|move|block) (?:the )?(?:(?:newsletter|number|list) )?(.+?)(?: please)?")
_STATUS = {"sent": "request already sent", "refused": "refused", "unknown": "unconfirmed, won't retry",
           "move": "move rule on", "block": "block rule on"}


def here(brain):
    return not (brain.on_schedule or getattr(brain, "away_speaker", None) or getattr(brain, "perhaps_not_me", False)
                or getattr(getattr(brain, "always_allow", None), "standing_in", False)
                or brain.actions.last_moment.source not in ("", "voice", "typed") or brain.actions._locked())


def _match(what, row):
    word = normalize(what)
    return word and (word in normalize(row.name) or word == normalize(row.address)
                     or word in normalize(row.address.split("@")[1].split(".")[0]))


class Review:
    def __init__(self, brain):
        self.brain, self.runner = brain, brain.actions
        self.mailbox, self.history = self.runner.outlook, history(brain)
        options = getattr(getattr(brain, "cfg", None), "raw", {}).get("inbox") or {}
        self.days = max(7, min(365, int(options.get("newsletter_days", DAYS))))
        self.most = max(100, min(20000, int(options.get("newsletter_limit", MOST))))
        self.stopped = threading.Event()
        self.busy = self.waiting = self.done = self.unresolved = False
        self.pending = self.approved = None
        self.rows, self.selected, self.previous = {}, {}, {}
        self.expires = 0
        self.deferred = None

    def current(self):
        return (not self.stopped.is_set() and self.brain.newsletter_review is self
                and self.runner.outlook is self.mailbox and here(self.brain))

    def stop(self):
        if self.done and not self.busy:
            return "That newsletter review has finished."
        self.stopped.set()
        if self.pending and self.runner.pending is self.pending:
            self.runner.moved_on()
        return "Stopping there. I'll report any requests already made." if self.done else "Stopped the newsletter scan. Nothing sent."

    def _background(self, work, report, progress):
        """Use the inbox's existing quiet moment for a late answer. Don't arm a stale question."""
        self.busy = True
        done, told = threading.Event(), threading.Event()
        ready = getattr(self.brain.inbox, "ready", None)
        result = None

        def finish():
            self.busy = False
            if not self.current() and not (self.done and here(self.brain) and self.brain.newsletter_review is self):
                return ""
            if result is None:
                return "I couldn't finish checking. Review the newsletter history before trying again." if self.done else "I couldn't check the inbox. Nothing sent."
            return report(result)

        def run():
            nonlocal result
            try:
                result = work()
            except Exception:
                pass  # mailbox errors can contain other people's words
            finally:
                done.set()
            told.wait()
            if late:
                if ready:
                    ready(finish)
                else:
                    self.deferred = finish
                    self.waiting = True
                    self.busy = False

        threading.Thread(target=run, name="newsletter-review", daemon=True).start()
        late = not done.wait(QUICK)
        told.set()
        if late:
            return progress if ready else progress + " Say “review my newsletters” for the result."
        return finish() or "Stopped."

    def resume(self):
        self.waiting = False
        finish, self.deferred = self.deferred, None
        return finish() if finish else self.present()

    def start(self, follow):
        if follow:
            return self._background(self.follow, unkept, "I'm checking which lists still write. Say “stop the newsletter scan” to stop.")

        def look():
            rows = scan(self.mailbox, self.days, self.most, self.current)
            self.previous = self.history.records()
            rows.sort(key=lambda r: (r.spam, r.unsure, r.how == "manual"))
            self.rows = dict(enumerate(rows, 1))
            self.selected = {n: r.how for n, r in self.rows.items() if not r.unsure and self.option(r) in ("post", "email")}
            return True
        return self._background(look, lambda _: self.present(), "I'm checking your newsletters in the background. Say “stop the newsletter scan” to stop.")

    def follow(self):
        sent = {k: at for k, (status, at) in self.history.records().items() if status == "sent"}
        due = {k: at for k, at in sent.items() if time.time() - at >= WEEK}
        if not due:
            return "It hasn't been a week since those requests." if sent else "I have no confirmed newsletter requests to check."
        still = {}
        for page in _pages(self.mailbox, self.days, self.most, self.current):
            for m in page:
                info = headers.evidence(m)
                key = _key(m, info)
                if key in due and m["at"] > datetime.fromtimestamp(due[key]):
                    account = m.get("account")
                    if not info.mismatch and (not account or info.recipient == account[1]):
                        still[key] = (info.list_id or m["address"]) + (f" to {account[1]}" if account else "")
        if still:
            return "Still writing since the requests: " + ", ".join(still.values()) + "."
        return "I didn't find later mail from those lists in the messages I checked."

    def option(self, row):
        for key in (row.key, row.rule_key):
            if key in self.previous:
                return ""
        if row.web or row.opened:
            return ""
        if row.how != "manual":
            return row.how
        if row.account and row.can_move and getattr(self.brain, "newsletter_rules", None):
            return "block" if row.spam else "move"
        return ""

    def present(self):
        if not self.current() or self.done:
            return "That review has ended."
        if self.runner.awaiting() and self.runner.pending is not self.pending:
            self.waiting = True
            return "The newsletter scan is ready. Say “review my newsletters” after the other question."
        self.waiting = False
        if not self.rows:
            return f"I found no newsletters to unsubscribe from in the last {self.days} days, up to {self.most} messages per inbox."
        return self.show()

    def _line(self, n, row):
        action = self.option(row)
        previous = self.previous.get(row.key) or self.previous.get(row.rule_key)
        if previous:
            what = _STATUS[previous[0]]
        elif self.selected.get(n) in ("block", "move"):
            what = "local rule for future mail to " + ("Junk" if self.selected[n] == "block" else "Newsletters")
        elif row.opened:
            what = "partly read, left alone"
        elif row.spam:
            what = "suspicious, never answer. " + (f"Say “block newsletter {n}” for a Junk rule" if action else "Block in Outlook")
        elif action == "post":
            what = "one click"
        elif action == "email":
            what = f"email {row.target}"
        else:
            what = "yours to do" + (" (web preview only)" if row.web else " (no verified way out offered)")
            if action == "move":
                what += f". Say “move newsletter {n}” for a rule"
        return f"{'☑' if n in self.selected else '☐'} {n}. {row.label} ({row.address}) — {len(row.ids)} received, {row.opened} read — {what}"

    def show(self):
        self.approved = None
        if self.pending and self.runner.pending is self.pending:
            self.runner.pending = None
        self.pending = None
        if not self.rows:
            if self.runner.display and hasattr(self.runner.display, "forget_card"):
                self.runner.display.forget_card("unsubscribe")
            return "There's nothing left on that list. I haven't sent anything."
        self.expires = time.monotonic() + 300
        lines = [f"Last {self.days} days, up to {self.most} messages per inbox. Read flags are estimates."]
        for title, group in (("Newsletters", 0), ("Not sure", 1), ("Possible spam", 2)):
            entries = [self._line(n, r) for n, r in self.rows.items() if (2 if r.spam else int(r.unsure)) == group]
            if entries:
                lines.extend([title, *entries])
        lines.append("Say “not the book shop” or “tick newsletter 2”. Only ticked actions go ahead after yes.")
        if self.runner.display:
            self.runner.display.put_up("Newsletters you never read", unkept("\n\n".join(lines)), kind="newsletters", key="unsubscribe", private=True)
        actions = tuple((self.rows[n], how) for n, how in self.selected.items())
        details = []
        for row, how in actions:
            if how == "email":
                details.append(f"{row.label} by email to {row.target} with “unsubscribe” as the subject and message")
            elif how == "post":
                details.append(f"{row.label} by one click")
            else:
                folder = "Junk" if how == "block" else "Newsletters"
                details.append(f"move future unread mail from {row.label} ({row.address}) to {folder} while Jarvis runs")
        if not actions:
            return unkept("Nothing ticked. These are yours to do. " + ". ".join(self._line(n, r) for n, r in self.rows.items()) + ". Nothing sent.")
        question = "Apply just the ticked newsletter actions? This can't be undone. Shall I go ahead?"
        # The runner's trace gets the generic question. Only the private card and spoken review contain names.
        said = self.runner._ask(question, lambda: self.finish(actions), about=ABOUT, themselves=True)
        self.runner.bind_message()
        pending = self.pending = self.runner.pending

        def adjust(text):
            if pending is not self.runner.pending or not self.current():
                return "I can't use that list now. Nothing sent."
            t = normalize(text)
            if edit := _EDIT.fullmatch(t):
                return self.edit(edit)
            if confirm_reply(text, asked=question) == "yes":
                if self.unresolved:
                    return "I still need to know which sender you meant. Nothing sent."
                if t not in ("yes", "yes please"):
                    return "Please say yes or no to the list."
                self.approved = actions

        pending.adjust = adjust
        pending.refused = self.stopped.set
        return unkept("Ticked: " + ". ".join(details) + ". ") + said

    def edit(self, edit):
        verb, what = edit.groups()
        matches = [n for n, r in self.rows.items() if str(n) == what or not what.isdigit() and _match(what, r)]
        if len(matches) != 1:
            self.unresolved = True
            return "Which sender is unclear. Say the number on the card."
        n, = matches
        if verb in ("tick", "include", "move", "block"):
            action = self.option(self.rows[n])
            if action not in (("post", "email") if verb in ("tick", "include") else (verb,)):
                self.unresolved = True
                return "I can't do that safely. Nothing sent."
            self.selected[n] = action
        else:
            self.selected.pop(n, None)
            if verb != "untick":
                self.rows.pop(n)
        self.unresolved = False
        return self.show()

    def finish(self, approved):
        if self.done or self.approved is not approved or not self.current():
            return "I can't use that list now. Nothing sent."
        self.done = True
        return self._background(lambda: self.apply(approved), self.report, "I'm rechecking the ticked lists. Say “stop unsubscribing” to stop.")

    def report(self, results):
        lines = [f"{row.label} — {state}." for row, state in results]
        for n, row in self.rows.items():
            if n not in self.selected:
                lines.append(self._line(n, row) + " — left alone.")
        text = unkept("\n\n".join(lines))
        if self.runner.display:
            self.runner.display.put_up("Newsletter results", text, kind="newsletters", key="unsubscribe", private=True)
        return text

    def apply(self, approved):
        current = set(scan(self.mailbox, self.days, self.most, self.current))
        results = []
        for row, how in approved:
            result = "changed, couldn't confirm"
            if not self.current():
                result = "stopped before this one"
            elif row in current and self.option(row) == how:
                try:
                    if how in ("move", "block"):
                        result = f"{how} rule on" if self.history.claim(row.rule_key, how) else "already handled"
                    elif not self.history.claim(row.key):
                        result = "already attempted, won't repeat"
                    elif not self.current():
                        result = "stopped before this one"
                    else:
                        if how == "post":
                            accepted = headers.post(row.target)
                        else:
                            if row.account:
                                self.mailbox.unsubscribe_email(row.target, row.account)
                            else:
                                self.mailbox.unsubscribe_email(row.target)
                            accepted = True
                        self.history.result(row.key, "sent" if accepted else "refused")
                        result = ("request sent" if how == "post" else "sent to Outlook for delivery") if accepted else "refused, won't retry"
                except Exception:
                    result = "couldn't confirm, check before trying again"
            results.append((row, result))
        return results
