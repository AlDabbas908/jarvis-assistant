"""The card that comes back with a job. Keep observations separate from what was promised."""
from __future__ import annotations

import re
from pathlib import Path

from .conversation import shown


def row(what, state, reason="", proof=""):
    def line(value):
        return " ".join(shown(str(value or "")).split())[:500]
    return dict(what=line(what), state=state, reason=line(reason), proof=line(proof))


def card(title, rows, body="", *, key="", deeds=None, group=""):
    """Text also works on a display without the buttons. The HUD links into this very card."""
    lines = []
    for r in rows:
        lines.append(" · ".join(filter(None, (r.get("job"), r["what"], r["state"], r["reason"], r["proof"]))))
    result = dict(title=title, kind="proof", private=True, rows=rows, body=shown(body),
                  text="\n".join(lines) + ("\n\n" + body if body else ""))
    if key:
        result["key"] = "proof-" + key
    if group and deeds and deeds.reversible(group):
        result["undo"] = group
    return result


def combine(cards):
    if len(cards) == 1:
        return cards[0]
    rows, reports = [], []
    for c in cards:
        title = c["title"]
        rows.extend({**r, "job": title if not i else "", "undo": c.get("undo", "") if not i else ""}
                    for i, r in enumerate(c["rows"]))
        if c["body"]:
            reports.append(f"### {title}\n{c['body']}")
    return card("What I did", rows, "\n\n".join(reports))


def checked(p):
    return (p["state"] == "done" and p.get("checked") is True
            and all(file_row(f)["state"] == "Checked" for f in p.get("files", [])))


def messages_clear(job):
    return all(t["state"] == "sent" for t in job["tray"]) and all(s["got"] == "sent" for s in job["sent"])


def complete(job):
    wanted = [p for p in job["parts"] if p["state"] != "skipped"]
    return bool(wanted) and all(checked(p) for p in wanted) and messages_clear(job)


def part(p, over):
    if checked(p):
        evidence = p.get("proof") or "The review passed without an observation."
        return row(p["what"], "Checked", p.get("note"), evidence)
    if p["state"] == "done":
        return row(p["what"], "Unchecked", "No check came back." if over else "Waiting for a check.")
    if p["state"] == "waiting":
        return row(p["what"], "Needs you", p.get("note") or "Waiting for an answer.")
    if p["state"] == "skipped":
        return row(p["what"], "Skipped", p.get("note"))
    if p["state"] == "stuck" or over:
        return row(p["what"], "Not done", p.get("note") or "The job stopped before this step.")
    return row(p["what"], "In progress" if p["state"] == "doing" else "Not started")


def file_row(file):
    path = Path(file)
    try:
        if path.is_file() and (size := path.stat().st_size):
            return row(path.name, "Checked", "File found", f"{path.name} · {size:,} bytes")
    except (OSError, ValueError):
        pass
    return row(path.name, "Not done", "The file is missing or empty.")


def errand(job, body, deeds):
    over = job["state"] in ("done", "failed")
    rows = [part(p, over) for p in job["parts"]]
    for p, r in zip(job["parts"], rows):
        if p["state"] == "done" and not messages_clear(job) and re.search(r"\b(?:send|email|message|text|whatsapp|reply)\b", p["what"], re.I):
            r.update(state="Unchecked", reason="Sending hasn't been confirmed.", proof="")
        if p.get("files"):
            files = [file_row(f) for f in p["files"]]
            if any(f["state"] != "Checked" for f in files):
                r.update(state="Unchecked", reason="A file is missing or empty.")
            r["proof"] = " · ".join(filter(None, [r["proof"], *(f["proof"] for f in files)]))
    for s in job["sent"]:
        why = {"waiting": "Waiting for a connection.", "failed": "Sending failed. Check the chat before resending."}.get(s["got"], "No receipt. Check before resending.")
        rows.append(row(f"{s['kind'].capitalize()} to {s['name']}", "Checked", "Sent", s["at"]) if s["got"] == "sent"
                    else row(f"{s['kind'].capitalize()} to {s['name']}", "Unchecked", why))
    for t in job["tray"]:
        if t["state"] != "sent":
            rows.append(row(f"Message to {t['whom']['name']}", "Needs you" if t["state"] == "kept" else "Not done",
                            t.get("why") or ("Waiting for your yes." if t["state"] == "kept" else "Left unsent.")))
    linked = {f for p in job["parts"] for f in p.get("files", [])}
    rows.extend(file_row(f) for f in job["files"] if f not in linked)
    return card(job["title"][:1].upper() + job["title"][1:], rows, body, key=job["id"],
                deeds=deeds, group=job["id"] if over else "")


def observe(hands, action):
    """Read back the setting. No such check for a keystroke or a mere 'done' from a tool."""
    try:
        if action.tool == "volume" and not action.text:
            level, muted = hands.pc.volume_now()
            if (action.target == "set" and level == action.count or
                    action.target in ("mute", "unmute") and muted == (action.target == "mute")):
                return f"Read back {level}%, {'muted' if muted else 'sound on'}."
        if action.tool == "reminder":
            for r in hands.reminders.items:
                if r.what == action.text and r.due == action.target:
                    return f"Found the reminder for {r.due}."
    except Exception:
        pass  # missing evidence must never cause an action to run twice
    return ""


def actions(steps):
    """Only labels and checks, never the raw trace with message bodies and keystrokes."""
    from .actions.runner import Action
    from .hud.stage import describe

    rows = []
    for s in steps:
        if not isinstance(s, dict):
            continue
        a = Action.from_dict(s)
        if not a:
            continue
        what = describe(a)
        if s.get("error"):
            rows.append(row(what, "Not done", s["error"]))
        elif s.get("result") == "ask":
            rows.append(row(what, "Needs you", "Waiting for your answer."))
        elif s.get("result") == "held":
            rows.append(row(what, "Not done", "An earlier step needs attention."))
        elif s.get("checked") and s.get("result") in ("done", "data"):
            rows.append(row(what, "Checked", proof=s["checked"]))
        else:
            rows.append(row(what, "Unchecked", "I couldn't confirm the result."))
    return rows


def background(worker, job, said, existing):
    """The workers keep their own reports. Don't infer a finding from a model's summary."""
    title = (existing or {}).get("title") or job.get("title") or job.get("topic") or job.get("subject") or "Your job"
    rows = []
    if job["state"] == "failed":
        rows.append(row(title, "Not done", said))
    for p in job.get("pieces", []):
        if p["state"] != "done":
            rows.append(row(p["name"], "Not done", p.get("why") or "Called back before it finished."))
        elif p.get("source"):
            rows.append(row(p["name"], "Checked", "Source found in the search", p["source"]))
        else:
            rows.append(row(p["name"], "Unchecked", "No confirmed source for this part."))
    if job.get("left"):
        rows.append(row("Outside the report", "Not done", job["left"]))
    if job.get("report"):
        links = [s["url"] for s in job["sources"] if s["url"]]
        rows.append(row("Check the report's sources", "Checked", f"{len(links)} links matched the search.", links[0]) if links
                    else row("Check the report's sources", "Unchecked", "No links matched the search."))
        if job.get("file"):
            rows.append(file_row(job["file"]))
        else:
            rows.append(row("Save the report", "Not done", "The report is only on this card."))
    if worker.NAME == "vault":
        rows.extend(row(name, "Not done", "I couldn't read this file.") for name in job.get("bad", []))
        for title_written, path in job.get("written", {}).items():
            file = file_row(worker.folder / job["subject"] / path)
            rows.append({**file, "what": title_written})
        if job.get("done") and not job.get("written"):
            rows.append(row("Write the topics", "Unchecked", f"{job['done']} recorded. I haven't checked the notes individually."))
    else:
        rows.extend(file_row(f) for f in job.get("files", []))
        rows.extend(row("Review", "Needs you", why) for why in job.get("missing", []))
    if not rows:
        rows.append(row(title, "Unchecked", "There was no separate check."))
    result = card(title, rows, (existing or {}).get("text") or said, key=job.get("by") or job.get("group", ""),
                  deeds=worker.deeds, group=job.get("group"))
    return {**(existing or {}), **result}


def button(brain, text):
    """A stale card must never take back the last thing the user did instead."""
    m = re.fullmatch(r"undo job ([0-9a-f]{8,32})", text.strip().lower())
    if not m:
        return None
    group = m[1]
    c = getattr(brain.stage, "card", None) or {}
    if c.get("kind") != "proof" or not (c.get("undo") == group or any(r.get("undo") == group for r in c["rows"])):
        return "That card isn't up any more."
    if brain.on_schedule or brain.away_speaker or not brain.actions or brain.actions._locked():
        return "Use Undo on your computer when it's unlocked."
    if brain.actions.awaiting():
        return "Please answer the question that's open first."
    return brain.deeds.ask_undo(group)
