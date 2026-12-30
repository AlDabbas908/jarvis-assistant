"""Send one test message with lists in it to one person on the real WhatsApp, after his own words that were left in that chat's box are taken out.
It sends only when the box is empty, or holds the text in <left> with nothing changed but list numbers written twice.
python -I tools/try_list.py <checkout> <his chrome folder> <who, whole name> <file with what he had written there> <his user's name>"""
import json
import re
import sys
import time
from pathlib import Path

checkout, folder, who, left, user = sys.argv[1:6]
sys.path.insert(0, checkout)
from jarvis.own_chrome import ChromeError, OwnChrome  # noqa: E402
from jarvis.whatsapp import HalfWritten, WhatsApp, _lines, last_few  # noqa: E402

TEXT = f"This is Jarvis, {user}'s assistant. Only a test, there is nothing for you to do.\n\n*Checking that lists arrive whole*\n- first\n- second\n\n1. one\n2. two\n3. three\n\nThat is all. Thank you."
once = lambda s: [re.sub(r"^(\d+[.)]) \1 ", r"\1 ", line) for line in _lines(s)]
chrome = OwnChrome(Path(folder))
w = WhatsApp(chrome)
try:
    start = time.time()
    try:
        got = w.send_to(who, TEXT)
    except HalfWritten as e:
        mine = once(e.words) == _lines(Path(left).read_text(encoding="utf-8"))
        print("left in the box:", len(e.words), "letters. His own, word for word:", mine, flush=True)
        if not mine:
            sys.exit("not surely his: left alone, nothing sent")
        w.may_clear(e)
        got = w.send_to(who, TEXT)
    print("the test message:", repr(got), f"{time.time() - start:.1f}s", flush=True)
    row = next(r for r, _ in w.recent(lambda r: r["name"] == who, opens=0) if not r["group"])
    for m in w.read(row, last_few):
        if m["mine"] and "Only a test" in m["text"]:
            print("in the chat it reads:", json.dumps(m["text"]), m["status"])
except ChromeError as e:
    print("failed:", type(e).__name__, e)
finally:
    chrome.let_go()
