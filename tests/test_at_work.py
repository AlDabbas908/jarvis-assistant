"""What a job is doing at this moment, in words (at_work.py), and what the display is given of it."""
from datetime import datetime

import pytest

from jarvis import at_work

NOW = datetime(2026, 12, 29, 1, 5)


@pytest.mark.parametrize("tool,given,said", [
    ("WebSearch", {"query": "rent cap 2026"}, "Searching the web for rent cap 2026"), ("WebFetch", {"url": "https://www.bbc.co.uk/news/1?x=secret"}, "Reading bbc.co.uk"),
    ("Read", {"file_path": r"C:\Users\someone\Lab report.docx"}, "Reading Lab report.docx"), ("Write", {"file_path": "/home/x/Sources.md"}, "Writing Sources.md"),
    ("Bash", {"command": "python x.py", "description": "Compare the two versions"}, "Compare the two versions"), ("Bash", {"command": "curl -H key"}, "Working on the computer"),
    ("mcp__claude-in-chrome__navigate", {"url": "doi.org/10.1000/1"}, "Opening doi.org in Chrome"), ("mcp__claude-in-chrome__navigate", {"url": "back"}, "Going back a page in Chrome"),
    ("mcp__jarvis__send", {"kind": "whatsapp", "to": "Omar", "text": "private"}, "Writing a WhatsApp to Omar"), ("mcp__jarvis__look", {"what": "email_unread"}, "Looking in your email"),
    ("mcp__jarvis__progress", {"part": 1}, ""), ("TodoWrite", {}, ""), ("Read", {}, ""), ("WebFetch", {"url": "http://["}, "Reading a web page"), ("WebSearch", None, "Searching the web"),
])
def test_in_words(tool, given, said):
    assert at_work.in_words(tool, given) == said


def test_only_what_is_new_and_the_last_few():
    job = {}
    use = lambda q: [{"type": "tool_use", "name": "WebSearch", "input": {"query": q}}]
    assert at_work.note(job, use("a"), NOW) and not at_work.note(job, use("a"), NOW) and not at_work.note(job, "text", NOW)
    for i in range(20):
        at_work.note(job, use(str(i)), NOW)
    assert len(job["_now"]) == at_work.KEPT and job["_now"][-1] == {"at": "01:05", "what": "Searching the web for 19"}
