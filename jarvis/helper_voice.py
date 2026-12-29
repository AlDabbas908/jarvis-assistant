"""Short questions about all the helpers. Each queue still understands its own commands."""
from __future__ import annotations

import re

from .conversation import unkept
from .personality import normalize

_STATUS = re.compile(r"what (?:are you|are your helpers) (?:working on|doing in the background)(?: right now| now| at the moment)?|what's running in the background")
_DISPLAY = re.compile(r"(show|hide)(?: me)? (?:(?:the|your|my) )?(?:helpers|background jobs|threads)|hide them")
_KINDS = {"research": "research", "legion": "legion", "skill": "skill", "plugin": "plugin", "edit": "edit", "video": "edit", "photo": "edit",
          "lesson": "lesson", "lesson notes": "lesson", "page": "page", "storage": "storage", "preview": "preview", "vault": "vault", "design": "design", "tool": "tool", "deal": "deal"}
_STOP = re.compile(rf"(?:stop|cancel) (?:the |that |this )?(?:({'|'.join(_KINDS)}) (?:one|helper)|(?:photo |video |recording |audio )?(edit))")
_TIME = re.compile(r"how (?:long(?:er)? (?:will|should) (?:it|that|this) take|much longer(?: will (?:it|that) take)?)")


def _about(seconds):
    if seconds < 50:
        return "less than a minute"
    minutes = round(seconds / 60)
    return "about a minute" if minutes == 1 else f"about {minutes} minutes"


def _time(job):
    if job["state"] == "waiting":
        return "It hasn't started yet."
    if job["state"] == "asking":
        return "I need your answer first."
    if job["listening"]:
        return "I'll listen until the lesson ends."
    usual = job["duration"]
    if not usual:
        return (job["detail"].replace(" · ", ". ") + ". " if job["steps"] else "") + "I don't know how long it'll take yet."
    left = usual - job["elapsed"]
    if left <= 0:
        return "It's taking longer than usual. I can't say how much longer."
    return f"Going by past jobs, {_about(left)} more."


def _status(jobs):
    if not jobs:
        return "Nothing in the background just now."
    lines = []
    for state, lead in (("asking", "I need your answer on"), ("running", "I'm working on"), ("waiting", "Waiting in line")):
        titles = [unkept(j["title"]) for j in jobs if j["state"] == state]
        if titles:
            more = len(titles) - 2
            names = ", ".join(titles[:2]) + f" and {more} more" if more > 0 else " and ".join(titles)
            lines.append(f"{lead} {names}.")
    return " ".join(lines)


def handle(brain, text):
    t = re.sub(r"^(?:can you |could you |please )|(?: please| for me)$", "", normalize(text.replace("’", "'")))
    display, stop, timing = _DISPLAY.fullmatch(t), _STOP.fullmatch(t), _TIME.fullmatch(t)
    if not (display or stop or timing or _STATUS.fullmatch(t)):
        return None
    if brain.quizzing() or brain.noting() or brain.pipelines and (brain.pipelines.match(text) or brain.pipelines.teaching(text)):
        return None
    helpers = brain.helpers
    jobs = [j for j in helpers.snapshot() if j["state"] in ("running", "waiting", "asking")]
    if timing and not jobs:
        return None  # then it is about what they were talking of
    if display:
        if t == "hide them" and not (helpers.visible and jobs or brain.history and _DISPLAY.fullmatch(normalize(brain.history[-1][0]))):
            return None
        if not brain.stage:
            return "My display isn't open."
        show = display[1] == "show"
        if helpers.visible != show:
            brain.deeds.did("showed my helpers" if show else "hid my helpers", {"do": "helpers", "was": helpers.visible, "now": show},
                            back="Back as it was.", kept=False)
            helpers.show(show)
        return ("Here they are." if jobs else "They'll show up when there's work.") if show else "Out of sight."
    if stop:
        kind = stop[1] or stop[2]
        matches = [j for j in jobs if j["kind"] == _KINDS[kind]]
        if not matches:
            return f"There's no {kind} job to stop."
        if len(matches) > 1:
            return f"There are {len(matches)} {kind} jobs. Pick the one to stop on the display."
        job = matches[0]
        if not helpers.stop(job["id"], confirmed=True):
            return "That one's no longer running."
        if job["listening"]:
            return "I've stopped listening. I'll write up the notes."
        return f"Stopped the {kind} job."
    if timing:
        running = [j for j in jobs if j["state"] == "running"] or jobs
        if len(running) == 1:
            return _time(running[0])
        return " ".join(f"The {j['kind']} job. {_time(j)}" for j in running[:2])
    return _status(jobs)
