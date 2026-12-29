"""What a longer job is doing at this moment, in a few words, from the tools it uses: "Reading bbc.co.uk", "Searching the web for rent caps".
Shown beside the job on the display. It is kept in memory only (`job["_now"]`): what was looked up isn't written down."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlsplit

KEPT = 8
_FILES = {"Read": "Reading", "NotebookEdit": "Working on", "Write": "Writing", "Edit": "Changing", "MultiEdit": "Changing"}
_CHROME = {"get_page_text": "Reading a page in Chrome", "read_page": "Reading a page in Chrome", "find": "Looking for something on a page", "form_input": "Filling in a page in Chrome",
           "computer": "Working on a page in Chrome", "tabs_create_mcp": "Opening a tab in Chrome"}
_OWN = {"ask_user": "Writing a question for you", "make_file": "Making a document", "act": "Putting something down for you", "board": "Looking over the board",
        "list_folder": "Looking through files", "find_files": "Looking through files", "calculate": "Working out sums", "read_skill": "Reading one of your skills"}
_LOOKS = {"whatsapp": "Reading in your WhatsApp", "email": "Looking in your email", "calendar": "Looking at your calendar", "school": "Looking at your school work"}


def _site(address) -> str:
    try:
        return (urlsplit(address if "//" in str(address) else f"https://{address}").hostname or "").removeprefix("www.")
    except ValueError:
        return ""


def _cut(words, most: int = 70) -> str:
    words = " ".join(str(words or "").split())
    return words if len(words) <= most else words[:most].rsplit(" ", 1)[0] + "…"


def in_words(tool: str, given: dict) -> str:
    """ "" for what says nothing to the user, such as writing down how far it is: the steps show that."""
    given = given if isinstance(given, dict) else {}
    if tool in _FILES:
        name = re.split(r"[\\/]", str(given.get("file_path") or given.get("notebook_path") or ""))[-1]
        return f"{_FILES[tool]} {_cut(name, 50)}" if name else ""
    if tool == "WebSearch":
        return f"Searching the web for {_cut(given.get('query'))}" if given.get("query") else "Searching the web"
    if tool == "WebFetch":
        return f"Reading {_site(given.get('url')) or 'a web page'}"
    if tool in ("Bash", "PowerShell"):
        return _cut(given.get("description")) or "Working on the computer"
    if tool in ("Glob", "Grep"):
        return "Looking through files"
    if tool in ("Task", "Agent"):
        return _cut(given.get("description")) or "Working on several things at once"
    if tool == "Skill":
        return f"Using the skill {_cut(given.get('skill') or given.get('command'), 40)}"
    if not tool.startswith("mcp__"):
        return ""
    _, server, name = [*tool.split("__", 2), "", ""][:3]
    if "chrome" in server.lower():
        if name == "navigate":
            site = _site(given.get("url")) if str(given.get("url") or "").strip().lower() not in ("back", "forward") else ""
            return f"Opening {site} in Chrome" if site else "Going back a page in Chrome"
        return _CHROME.get(name, "")
    if name == "look":
        return _LOOKS.get(str(given.get("what") or "").split("_")[0], "")
    if name == "search_web":  # these are ChatGPT's (errand_hands.py)
        return f"Searching the web for {_cut(given.get('question'))}" if given.get("question") else "Searching the web"
    if name in ("read_file", "write_file"):
        file = re.split(r"[\\/]", str(given.get("path") or given.get("name") or ""))[-1]
        return f"{'Reading' if name == 'read_file' else 'Writing'} {_cut(file, 50)}" if file else ""
    if name == "send":
        return f"Writing {'an email' if given.get('kind') == 'email' else 'a WhatsApp'}{' to ' + _cut(given['to'], 40) if given.get('to') else ''}"
    if name == "jarvis":
        from .job_hands import HANDS

        return HANDS[given["tool"]][1].capitalize() if given.get("tool") in HANDS else ""
    return _OWN.get(name, "")


def note(job: dict, content, now: datetime) -> bool:
    """Take in what it has just set about, from one message of it. True if there is something new to show."""
    new = False
    for x in content if isinstance(content, list) else []:
        said = in_words(str(x.get("name") or ""), x.get("input")) if isinstance(x, dict) and x.get("type") == "tool_use" else ""
        kept = job.get("_now") or []
        if said and not (kept and kept[-1]["what"] == said):
            job["_now"], new = [*kept, {"at": now.strftime("%H:%M"), "what": said}][-KEPT:], True
    return new
