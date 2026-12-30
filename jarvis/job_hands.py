"""What Jarvis does himself that a job (errands.py) may have him do: some of his actions of actions/runner.py, by name.

Which of them a job has is settled when it is planned, from the user's own words and before it has read anything: what it reads later can't add one.
None of these sends, buys or deletes, none presses keys, and none may leave a question of its own waiting, which the user's next words to him
would then answer. Many of his features do that outside runner.pending, so each has the only `target`s that don't. Before adding one, read what it calls.
"""
from __future__ import annotations

import re

from . import reviewed_job  # the narrower set of tools for an errand the user reviewed
from .actions.pc import ActionError
from .actions.runner import TOOLS, Action

# name: (what has to be there on the runner, what it is, for the plan, the targets it may have, or None for any)
HANDS = {
    "calendar_free": ("outlook", "say when they are free", None),
    "orders": ("orders", "their parcels and subscriptions", ("parcels", "subscriptions", "cost")),
    "track": ("trackers", "the lists he keeps for them", ("show", "next", "new", "add", "due", "step", "tick", "done", "status")),
    "group_project": ("group_projects", "how their group projects stand", ("show",)),
    "ia": ("ias", "where their IAs have got to", ("progress", "all", "due")),
    "saved_check": ("saved", "whether a document is saved", None),
    "project_ask": ("projects", "how a Claude project of theirs is going", None),
    "pc_health": ("health", "how the computer is doing", None),
    "my_note": ("my_notes", "look in their notes", ("read",)),
    "make_playlist": ("playlists", "make a Spotify playlist and start it", ("new",)),
    "watch_page": ("pages", "keep an eye on a web page from now on", None),
    "desktop_look": ("looks", "dark or light mode", ("dark", "light")),
    "open": ("pc", "open an app", None),
    "show_card": ("display", "put a text on his display", None),
}
ONLY_LOOKS = {"calendar_free", "saved_check", "project_ask", "pc_health", "my_note", "orders", "group_project", "ia"}  # may be asked again
MOST = 40  # in one job
_WATCH = re.compile(r"(?:(?:below|under|above|over) .+|on sale|in stock|cheaper|changes|says .+)", re.I)


def there(runner) -> list[str]:
    """Those he has on this computer."""
    return [t for t, (needs, *_) in HANDS.items() if getattr(runner, needs, None) is not None]


def to_plan(runner) -> str:
    return ", ".join(f"{t} ({HANDS[t][1]})" for t in there(runner))


def tool(names: list[str]) -> tuple[str, dict]:
    """(what the job's Claude is told of it, what it takes)"""
    text = {"type": "string"}
    said = {"watch_page": " On a job, target has to have the page's address in it, and you can only start a watch."}
    only = lambda t: f" On a job, target can only be {' or '.join(HANDS[t][2])}." if HANDS[t][2] else said.get(t, "")
    return ("Have Jarvis do one of these himself, as when the user asks him. Only what the job asks for. What comes back is your answer: he doesn't say it to them. "
            "Some go on by themselves for a while after he answers.\n" + "\n".join(f"- {t}: {TOOLS[t]}{only(t)}" for t in names)), \
        {"tool": {"type": "string", "enum": names}, "target": text, "text": text, "to": text, "subject": text, "count": {"type": "integer"}}


def action(names: list[str], a: dict) -> Action:
    t = a.get("tool")
    if t not in names or t not in HANDS:
        raise ActionError("That wasn't settled on for this job.")
    said = {k: str(a.get(k) or "").strip() for k in ("target", "text", "to", "subject")}
    if HANDS[t][2] and said["target"].lower() not in HANDS[t][2]:
        raise ActionError(f"On a job, target can only be {' or '.join(HANDS[t][2])}. The rest is for the user to ask for.")
    if t == "open" and re.search(r"[./\\:]", said["target"]):
        raise ActionError("Only an app can be opened, by its name.")
    if t == "watch_page" and not (_WATCH.fullmatch(said["text"]) and re.search(r"https?://\S+", said["target"])):
        raise ActionError("Give the page's whole address in target, and in text what to look out for, as described.")
    count = a.get("count")
    return Action(t, **said, count=count if isinstance(count, int) and not isinstance(count, bool) else 0)


def do(runner, a: Action) -> str:
    """Do it, in runner.for_a_job. Two of them are read directly, as asking him about them takes back what he was about to ask or tell the user."""
    if a.tool == "my_note":
        notes = runner.my_notes
        found = notes._find(a.to) if a.to and a.to.lower() not in ("all", "last") else notes.notes()[:1] if a.to.lower() == "last" else notes.notes()
        return "\n".join(f"[{n.at.partition('#')[0]}] {n.text}" for n in found[:30]) or "There is no such note."
    if a.tool == "project_ask":
        from .projects import STATUS

        return runner.projects._read(runner.projects._get(a.target), a.text or STATUS)
    if a.tool == "show_card":
        return runner._do(a)[1]
    runner._job.cards = cards = _Cards()
    try:
        kind, said = runner._do(a)
    finally:
        runner._job.cards = None
    return "\n\n".join([said or kind, *cards.had])


class _Cards:
    """In place of his display: what he would have put on it goes to the job, as it often says more than he does."""
    def __init__(self):
        self.had = []

    def put_up(self, title: str = "", text: str = "", *_, **more):
        self.had.append(f"{title}\n{text}".strip()[:8000])

    def __getattr__(self, name):
        return lambda *a, **k: None
