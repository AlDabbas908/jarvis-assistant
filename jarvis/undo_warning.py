"""Warnings at readback. Keep the exact question used by confirmation, retry,
translation and paired-device checks intact. Never change the proposed message."""
from dataclasses import replace

from .conversation import hidden, shown


def warning(p):
    if not p or not getattr(p, "run", None) or p.parked or p.needs:
        return ""
    if p.phone_file:
        return "I can't recall a saved copy."
    if p.about.startswith("Working on the screen") or p.allow == "screen":
        return "I can't undo that in the app."
    if p.about.startswith("You are about to hand in "):
        return "I can't take back a submission."
    if p.leaving or p.sending or p.delivery or p.allow == "message" or p.about.startswith("Whether you may send"):
        return "Once sent, I can't take it back."
    if p.about == "forgetting a computer's setup" or p.question.lstrip("\ue000").startswith(("Forget ", "Shall I forget ")):
        return "I can't restore that once forgotten."
    if p.allow == "install" or p.about in ("your Mac's apps", "apps to install or update"):
        return "I can't undo that here."
    if p.allow == "power" or "Anything unsaved" in p.question or "Save anything you need" in p.question:
        return "I can't bring unsaved work back."
    return ""


def readback(text, pending):
    """Only the last prompt, never a similar sentence inside quoted content."""
    words = warning(pending)
    if not text or not words or not (shown(text).rstrip().endswith(("?", "Press Enter to send it.")) or pending.question in text):
        return text
    if words in hidden(text) and pending.allow == "power":
        return text
    return with_warning(text, words)


def with_warning(text, words):
    # Don't insert words inside an email, filename or quoted question, or let
    # a warning in imported content suppress our own.
    i = max(text.rfind(" Shall I "), text.rfind(" Press Enter "))
    if i > 0 and text[i:] == shown(text[i:]) and "?" not in text[i:-1]:
        if text[:i].endswith(words):
            return text
        return f"{text[:i]} {words}{text[i:]}"
    return f"{words} {text}"


def before_yes(brain, reply, bus):
    pending = getattr(getattr(brain, "actions", None), "pending", None)
    if not (words := warning(pending)):
        return reply
    text, spoken = readback(reply.text, pending), readback(reply.spoken, pending)
    from .phone_buttons import pressed

    if text != reply.text and not (pending.phone_file or pressed.get()):
        return replace(reply, before_readback=words)
    if text != reply.text and getattr(brain, "away_speaker", None):
        # Files and saved buttons bind a yes to the exact question (sometimes its digest).
        # Send the warning as a separate line on that same turn.
        bus.publish("reply", text=words, model="instant", route="instant", seconds=0)
        text = reply.text
    return replace(reply, text=text, spoken=spoken)
