"""How much of each long message in a chat Jarvis reads from the real WhatsApp page. Sends nothing, prints no message text.
python -I tools/read_long.py <checkout> <his chrome folder> <who>"""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

checkout, folder, who = sys.argv[1:4]
sys.path.insert(0, checkout)
from jarvis.chats import Chats  # noqa: E402
from jarvis.own_chrome import ChromeError, OwnChrome  # noqa: E402
from jarvis.whatsapp import WhatsApp, last_few  # noqa: E402

chrome = OwnChrome(Path(folder))
w = WhatsApp(chrome)
chats = Chats(SimpleNamespace(whatsapp=w, runner=SimpleNamespace(display=None, user="x"), contacts=SimpleNamespace(find=lambda n: []), right=SimpleNamespace(has=lambda *a: False)))
try:
    found, _ = chats.find(who, "voice")
    if len(found) != 1 or found[0]["group"]:
        sys.exit(f"{len(found)} chats fit")
    for what, enough in (("whole", lambda ids: len(ids) >= 60), ("newest", last_few)):
        start = time.time()
        got = w.read(found[0], enough)
        print(what, f"{time.time() - start:.1f}s", len(got), "messages, long ones:", json.dumps([(m["id"][-8:], m["at"], len(m["text"]), bool(m.get("long"))) for m in got if len(m["text"]) > 600 or m.get("long")]), flush=True)
except ChromeError as e:
    print("failed:", type(e).__name__, e, "cause:", repr(e.__cause__ or e.__context__))
finally:
    chrome.let_go()
