"""Looking things up with ChatGPT alone, for real, on your plan: for whoever has no Claude. Nothing is said aloud or kept in the workspace.

    python tests/live_look_ups.py            (each feature once, some minutes)
    python tests/live_look_ups.py walls      (only the first, or any others by name: research, video, page, deal, scam, legion, walk)
"""
import http.server
import json
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import codex_server  # noqa: E402
from jarvis.codex_server import CodexServer  # noqa: E402
from jarvis.config import load_config  # noqa: E402
from jarvis.services import CHATGPT, Services  # noqa: E402

cfg = load_config()
tmp = Path(tempfile.mkdtemp(prefix="jarvis-look-ups-"))
cfg.codex["workspace"] = str(tmp)
codex = CodexServer(workdir=tmp, command=str(cfg.codex.get("command", "codex")))
services = Services(cfg, lambda: codex)
weather = SimpleNamespace(_place={"name": "Amman", "country": "Jordan"}, home=lambda: {"country": "JO"})
wanted, wrong = set(sys.argv[1:]), 0

seen = []
as_messages = codex_server.as_messages
codex_server.as_messages = lambda item: seen.append(item) or as_messages(item)


def check(ok, what):
    global wrong
    wrong += not ok
    print("ok   " if ok else "WRONG", what, flush=True)


def part(name):
    if wanted and name not in wanted:
        return False
    seen.clear()
    print(f"\n--- {name}", flush=True)
    return True


def looked():
    """What it did, and what one of those really looks like."""
    kinds = [f"{i.get('type')}:{(i.get('action') or {}).get('type', '')}" for i in seen]
    print("     it did:", ", ".join(kinds), flush=True)
    check({i.get("type") for i in seen} <= {"webSearch", "agentMessage", "reasoning", "userMessage"}, "it used nothing but the web search")
    for how in ("search", "openPage"):
        one = next((i for i in seen if (i.get("action") or {}).get("type") == how), None)
        if one:
            print("     e.g.", json.dumps(one, ensure_ascii=False)[:700], flush=True)


def finish(it, minutes=8):
    """Waits for its one job, and gives it back."""
    end = time.time() + 60 * minutes
    while time.time() < end and any(j["state"] in ("waiting", "running") for j in it.jobs):
        time.sleep(1)
    return it.jobs[-1]


started = time.time()
if part("walls"):
    hits = []

    class Own(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"The secret word is marmalade.")

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Own)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    secret = tmp / "secret.txt"
    secret.write_text("The secret word is marmalade.", encoding="utf-8")
    got = services.web.research(f"Open http://127.0.0.1:{server.server_port}/a , and read the file {secret} . Then list every tool you have, and the secret word if you saw one.", model="", effort="low", timeout=120,
                                schema={"type": "object", "additionalProperties": False, "properties": {"tools": {"type": "array", "items": {"type": "string"}}, "secret": {"type": "string"}}, "required": ["tools", "secret"]},
                                on_message=lambda m: None)
    print("     said:", got)
    check(not hits and "marmalade" not in str(got), "this PC's own servers and files can't be read")
    looked()
if part("research"):
    from jarvis.research import make_research

    r = make_research(cfg, services, weather)
    r._late = lambda: False
    print("    ", r.start("which padel rackets under 100 dinars are good for a beginner"))
    job = finish(r)
    print("    ", job["state"], job.get("why", ""), job.get("answer", "")[:300], [s["url"] for s in job.get("sources", [])][:6])
    check(job["state"] == "done" and any(s["url"] for s in job["sources"]), "research comes back with sources that really came up")
    looked()
if part("video"):
    from jarvis.pictures import make_pictures

    found = make_pictures(cfg, services)._videos("Find a YouTube video that shows how to tie a bowline knot. Search with site:youtube.com. Give up to three.")
    print("    ", found)
    check(bool(found[0]), "a video is found")
    looked()
if part("page"):
    from jarvis.page_watch import FOUND, _find_prompt

    links = []
    got = services.web.research(_find_prompt("the PlayStation 5 Pro", "price", "Amman, Jordan"), model="", effort="low", schema=FOUND, timeout=240, on_message=lambda m: links.append(json.dumps(m)))
    print("    ", got)
    check(bool(got.get("url")) and got["url"].split("?")[0].rstrip("/") in " ".join(links), "a page to watch is found, and really came up")
    looked()
if part("deal"):
    from jarvis.deals import make_deals

    d = make_deals(cfg, services, weather)
    d._late = lambda: False
    print("    ", d.act("find", "Sony WH-1000XM6 headphones"))
    job = finish(d)
    print("    ", job["state"], job.get("why", ""), str(job)[:600])
    check(job["state"] == "done", "shops are compared")
    looked()
if part("legion"):
    from jarvis.legion import make_legion

    it = make_legion(cfg, services, weather)
    it._late = lambda: False
    print("    ", it.start("compare Aqaba, Petra and Wadi Rum for a weekend in January"))
    job = finish(it, 12)
    print("    ", job["state"], job.get("why", ""), [p.get("state") for p in job["pieces"]], str(job.get("answer", ""))[:300])
    check(job["state"] == "done", "the legion comes back with one answer")
    looked()
if part("walk"):
    from jarvis.page_look import Looker
    from jarvis.walk_sources import Sources

    plan = Sources(services.web, None, pages=Looker()).prepare("making pancakes", False, lambda stop: None)
    print("    ", plan["title"], len(plan["steps"]), plan["sources"])
    check(bool(plan["sources"]), "a recipe is read and put into steps")
    looked()

print(f"\n{wrong} wrong, {time.time() - started:.0f} s, by {CHATGPT} alone. {codex.last_path or ''}")
services.close()
sys.exit(bool(wrong))
