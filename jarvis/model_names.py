"""The models panel in plain words: what each kind of request is, and which model takes it."""
from __future__ import annotations

import re

# route: (what it is called on the display, what it covers). The descriptions in config.yaml are written for the router to read.
JOBS = {
    "chat": ("Everyday chat", "Small talk, quick facts and simple questions"),
    "pc": ("Doing things for you", "Apps, windows, music, messages, email and your calendar"),
    "writing": ("Writing", "Emails, summaries and longer explanations"),
    "coding": ("Code", "Scripts, formulas and fixing what doesn't run"),
    "reasoning": ("Hard questions", "Maths, planning and tricky decisions"),
    "screen": ("Your screen", "Questions about what you can see"),
    "show_how": ("Showing you how", "Circling what to click, one step at a time"),
    "board": ("The whiteboard", "Explaining something with a drawing"),
    "vault": ("Your notes", "Answers from your own notes and class files"),
}
EFFORT = {"low": "Answers quickly", "medium": "Thinks first", "high": "Thinks hard", "xhigh": "Thinks very hard", "max": "Thinks as hard as it can"}


def model_name(model: str) -> str:
    """"Claude Opus 5.6" from "claude-opus-5-6", "GPT-6.2 Sol" from "gpt-6.2-sol". Anything else stays as it is."""
    m = re.fullmatch(r"claude-([a-z]+)((?:-\d{1,2})*)(?:-\d{8})?", model)
    if m:
        return " ".join(filter(None, ("Claude", m[1].capitalize(), m[2].strip("-").replace("-", "."))))
    m = re.fullmatch(r"gpt-([\d.]+)((?:-[a-z]+)*)", model)
    return f"GPT-{m[1]}{m[2].replace('-', ' ').title()}" if m else model


def answering(route) -> dict:
    """Which model takes a route just now, and how hard it thinks."""
    return {"by": model_name(route.model), "how": EFFORT.get(route.effort, route.effort)}


def job(route) -> dict:
    """What the panel says about a route. One the user added goes by its own name and the first sentence of its description."""
    title, about = JOBS.get(route.name) or (route.name.replace("_", " ").capitalize(), re.split(r"(?<=[.!?])\s", route.description.strip())[0].rstrip("."))
    return {"title": title, "about": about, **answering(route)}
