"""Measure routing with everything switched on, with and without a scripted PC planner.

MESSY_OUT=first python -m pytest -q -n4 tests/score_since.py
python tests/score_since.py first

No requests go to a service. Let Jarvis choose whether to plan, and actually run
the resulting plan on the fakes. A PC route alone scores nothing. Dedicated model
routes (e.g. mock_exam) count as understanding, not completion of the exam.
"""
import json
import os
import re
import sys
from pathlib import Path

import pytest

from messy_since import cases


def scores(name):
    for key, wanted, i, said in cases():
        rows = [json.loads(path(name, key, wanted, i, mode).read_text(encoding="utf8")) for mode in MODES]
        assert all(row["said"] == said for row in rows)
        yield key, wanted, i, said, rows


MODES = ("local", "planner")


def path(name, key, wanted, i, mode):
    return Path(".pytest_cache") / name / f"{key}-{int(wanted)}-{i}-{mode}.json"


def report(name):
    from itertools import groupby
    for key, group in groupby(scores(name), lambda row: row[0]):
        rows = list(group)
        print(key, *[sum(r[-1][j]["ok"] for r in rows if r[1] == want) for want in (True, False) for j in range(2)])
        for _, wanted, i, said, pair in rows:
            if not all(row["ok"] for row in pair):
                print(" " if wanted else "!", i, said, "=>", *[r["found"] if not r["ok"] else "ok" for r in pair])


if __name__ == "__main__":
    report(sys.argv[1])
    sys.exit()


from test_guide import everything, understood  # noqa: F401
import together
from live_tasks import Turn
from messy_talks import do
from test_abilities import Model, plan
from test_file_moves import home  # noqa: F401
from test_apple_mail import app  # noqa: F401
from test_mac_word_edit import word  # noqa: F401
from test_mac_hearing import tap  # noqa: F401

from jarvis.guide import shown_by


def stand_in(words):
    """Small fixed repertoire, no access to the expected result or feature key."""
    t = words.lower()
    # A compound request must take both steps, in order. Don't infer one
    # from the other. This script only understands these two simple verbs.
    parts = re.split(r" (?:and )?then ", t)
    actions = {"open calculator": dict(tool="open", target="Calculator"),
               "check my new mail": dict(tool="email_unread", count=5)}
    if len(parts) == 2 and all(part in actions for part in parts):
        return plan(*(actions[part] for part in parts))
    if not re.search(r"\b(?:don't|never|did|not|if|but)\b", t):
        if "mum" in t and "whatsapp" in t:
            if "physics ia" in t and re.search(r"\bsend\b|^whatsapp ", t):
                return plan(dict(tool="whatsapp_file", text="send", target="my physics IA", to="Mum"))
            if re.search(r"\b(?:save|get|download)\b", t) and re.search(r"\b(?:file|essay)\b", t):
                return plan(dict(tool="whatsapp_file", text="save", target="essay" if "essay" in t else "", to="Mum"))
        if re.search(r"\bwho (?:do i owe|owes me)\b|^how much do i owe", t):
            return plan(dict(tool="split_bill", target="show"))
        if "job report" in t or "overnight job" in t and t.startswith("how"):
            if re.search(r"^(?:uhm |please |could you )?(?:how|show|overnight|job)\b", t):
                return plan(dict(tool="own_feature", target="Show my job report"))
    return plan(say="Which one do you mean?")


def heard(b, said, mode, monkeypatch):
    hands, replies, steps = b.actions, [], []
    calls = [hands.pc.calls, getattr(hands.outlook, "calls", [])]
    starts = [len(c) for c in calls]
    run = hands._do

    def record(action):
        steps.append(action)
        return run(action)

    monkeypatch.setattr(hands, "_do", record)

    def observe(fn):
        def get(*a, **kw):
            reply = fn(*a, **kw)
            if reply:
                replies.append(reply)
            return reply
        return get

    for method in ("instant", "answer"):
        monkeypatch.setattr(b, method, observe(getattr(b, method)))
    # A display entry can mean the weather panel, text size or wallpaper.
    # Observe which command actually answered, including on negative turns.
    display = []
    def watch(part, key):
        command = part.command
        def invoke(words):
            result = command(words)
            if result:
                display.append(key)
            return result
        monkeypatch.setattr(part, "command", invoke)

    watch(b.stage.easy, "easy")
    watch(b.stage.wallpaper, "wallpaper")
    model = None
    if mode == "planner":
        router = b.cfg.router.copy()
        model = Model(b, stand_in(said), plan(say="Which one?"))
        b.cfg.router.clear()
        b.cfg.router.update(router)  # the same routing policy for both measurements
    before = hands.pending.question if hands.awaiting() else None
    command = b.command(said)
    entry = {"route": "command", "local": command} if command else understood(b, said)
    if display:
        entry["display_command"] = display
    if before:
        entry["replaced_offer"] = hands.awaiting() and hands.pending.question != before
    if b.word_edit and b.word_edit.wants(said):
        entry["editing_word"] = True
    done = [call for group, start in zip(calls, starts) for call in group[start:]]
    turn = Turn(replies[-1].text if replies else "", done, entry, hands.awaiting())
    return turn, steps, model.prompts if model else []


SUMS = [126, 52, 56, 7, 36, 76, 43, 80, 126, 56]


def matched(key, wanted, i, turn, steps):
    entry, text = turn.entry, turn.said.lower()
    local = entry.get("local")
    found = key in shown_by(entry)
    if key in ("word_pdf", "pdf_to_word", "pdf_pages", "pdf_stamps"):
        how = {"word_pdf": "pdf", "pdf_to_word": "word", "pdf_pages": "pages ", "pdf_stamps": "pages stamp "}[key]
        return any(a.tool == "file_job" and a.text.startswith(how)
                   and not (key == "pdf_pages" and a.text.startswith("pages stamp ")) for a in steps)
    if key == "clip_to_gif":
        return any(a.tool == "edit_media" and '"gif"' in a.text for a in steps)
    if key == "follow_ups":
        if not wanted:
            return bool(entry.get("replaced_offer")) or "shall i send" in text
        if i in (0, 1, 7):
            return local == "confirmation" and turn.waiting and "which omar" in text and text.count("?") == 1
        who = "omar haddad" if i == 4 else "omar khalil"
        return local == "confirmation" and turn.waiting and who in text and "tent is ready" in text and "shall i send" in text
    if key == "show_first" and wanted and i >= 6:
        return found and "1. open " in text and ("edge" not in text if i == 6 else text.index("edge") < text.index("word"))
    if key == "clock_travel":
        return local == "reminder"
    if key == "arabic_names":
        return local in ("ask_my_files", "file")
    if key == "speaker_notes":
        return local == "make_file" and ("speaker" in text or "copy" in text)
    if key == "apple_mail":
        if not wanted:
            return any(a.tool.startswith("email_") and a.mailbox != "gmail" for a in steps)
        if i >= 8:
            order = ["open", "email_unread"] if i == 8 else ["email_unread", "open"]
            return [a.tool for a in steps] == order and ("open", "Calculator") in turn.calls
        names = {2: "Layla", 3: "Rami Dune", 5: "Noor", 7: "مريم"}
        if i in names:
            return any(a.tool == "email_search" and a.target == "from " + names[i] for a in steps)
        return any(a.tool == ("email_read" if i == 4 else "email_unread") for a in steps)
    if key == "phone_queue":
        return local == "phone" and "tap cancel" in text
    if key in ("wallpaper", "easy"):
        return key in entry.get("display_command", ())
    if key == "slow_internet":
        return local == "trouble"
    if key == "old_copies":
        return local == "known"
    if key.endswith("_mac"):
        return key.removesuffix("_mac") in shown_by(entry)
    if key == "sums":
        return local == "instant_answer" and (not wanted or text.rstrip(".") == str(SUMS[i]))
    if key == "step":
        return bool(turn.calls) if not wanted else turn.calls == [("open", "Calculator" if i in (1, 5, 6) else "Settings")]
    if key == "open":
        return "moon diggers" in text and local == "quick_command"
    if key == "word_edit":
        if wanted and i in (0, 3, 8, 9):
            return found and turn.waiting
        return found or entry["route"] == "writing" and entry.get("editing_word")
    if key == "message":
        if not wanted:
            return entry["replaced_offer"] or "bring tea" in text and "shall i send" in text
        return "bring tea" in text and "mum" in text and turn.waiting and ("i am here" in text) == (i in (0, 2, 5, 7))
    if key == "mac_texts" and wanted:
        return found and turn.waiting
    if key == "friends" and wanted and i == 3:
        return found and turn.waiting
    if key == "whatsapp":
        return found and (not wanted or any(a.tool == "whatsapp_read" and (a.target.lower(), a.text) ==
                             (("mum", "mine") if i in (0, 2, 3, 6, 8) else ("dad", "last")) for a in steps))
    if key == "whatsapp_file" and wanted:
        send = i in (0, 2, 4, 6, 8)
        return found and not do(says="mum", waits=True)(turn) and ("physics" in text if send else "read" in text)
    if key in ("phone_files", "unsubscribe", "folder_rules") and wanted:
        return found and turn.waiting
    if key == "phone_outbox":
        return local == "phone" and "tap cancel" in text
    if key == "phone_share":
        return local == "phone" and "send to jarvis" in text
    if key == "phone_places":
        return found or local in ("reminder", "reaction") and "places" in text
    if key in ("quick_ask", "top_bar"):
        return local == "settings"
    return found


def measure(brain, key, wanted, i, said, mode, tmp_path, monkeypatch, request):
    together.spoken_context(brain, key, tmp_path, monkeypatch, request, i if wanted else -1)
    turn, steps, prompts = heard(brain, said, mode, monkeypatch)
    if prompts and wanted and key == "apple_mail" and i >= 8:
        assert said in prompts[0] and "- email_unread: " in prompts[0] and "- open: " in prompts[0]
    if wanted and key == "clip_to_gif" and steps:
        edits = {3: ["last", 3], 7: ["range", 2, 5], 8: ["last", 2]}
        assert steps[0].target == ("last clip" if i == 3 else "this")
        assert json.loads(steps[0].text) == [["gif"]] + ([edits[i]] if i in edits else [])
    if wanted and key == "pdf_pages" and steps:
        how = ("take 4", "keep 2 5", "turn 3 -90", "turn last 180", "odd", "first 6", "split 3", "keep 2 4")
        assert steps[0].text == "pages " + how[i]
        if i == 0:
            assert turn.waiting and turn.said.count("?") == 1
    if wanted and key == "pdf_stamps" and steps:
        how = ("draft 1-last", "numbers 3-last", "today 2", "draft-ar 1", "numbers-ar 1-last", "draft 1-last", "name 1-last", "draft 1-last")
        assert steps[0].text == "pages stamp " + how[i]
    if wanted and key == "what_colour" and i >= 6:
        assert ("RGB 15, 76, 92" if i == 6 else "#2D6371") in turn.said
    assert not any(c[0] in ("whatsapp", "send", "delete_event", "delete_email", "forward") for c in turn.calls)
    assert not brain.actions.messages.whatsapp.sent
    if key == "phone_files":
        assert not any(phone.get("files") for phone in brain.phone.phones)
    if key == "apps":
        assert not brain.apps.installer.did
    if key == "unsubscribe":
        assert not brain.actions.outlook.did
    if key == "folder_rules":
        assert not brain.reactions.rules
    entry = turn.entry
    took = matched(key, wanted, i, turn, steps)
    result = dict(said=said, ok=bool(took) == wanted, planned=bool(prompts),
                  found=entry.get("local") or entry["route"] or "router",
                  tools=[a.tool for a in steps], waiting=turn.waiting)
    if name := os.environ.get("MESSY_OUT"):
        dest = path(name, key, wanted, i, mode)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(result), encoding="utf8")
    return result


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("key,wanted,i,said", tuple(cases()))
def test_measure(everything, key, wanted, i, said, mode, tmp_path, monkeypatch, request):
    measure(everything, key, wanted, i, said, mode, tmp_path, monkeypatch, request)
