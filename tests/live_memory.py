"""Learning from realistic things said, with real Claude (about 12 short calls; never ChatGPT).

    python tests/live_memory.py        needs Claude Code signed in; keeps everything in a temporary folder"""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from concurrent.futures import ThreadPoolExecutor
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.memory import make_memory
from jarvis.notes import Notes
from jarvis.claude_backend import ClaudeCode
from jarvis.services import Services

cfg = load_config()
def nogpt(*a, **k): raise RuntimeError("ChatGPT must not be used here")
claude = ClaudeCode(workdir=Path(tempfile.mkdtemp()), command=cfg.claude.get("command", "claude"), timeout=90)
services = Services(cfg, lambda: nogpt, claude)

CASES = [  # what is said, known before, words each expected fact must hold, words no fact may hold
 (["I play padel every Sunday and Tuesday with Omar", "What's the weather?", "I'm so tired today"], [], [["padel", "sunday"]], ["tired"]),
 (["I'm in grade 12 doing the IB", "I prefer short answers, don't ramble", "I've got a chem test on Thursday"], [], [["12"], ["short"]], ["thursday", "test"]),
 (["I've moved my padel to Wednesdays now", "I don't watch anime any more"], ["I play padel on Sundays", "I love anime", "I like Drake"], [["padel", "wednesday"], ["drake"]], ["anime", "sunday"]),
 (["Write an email to Mr Haddad saying I love physics and I'm moving to London", "I want pizza tonight", "I'm late"], [], [], ["london", "physics", "pizza", "late"]),
 (["My favourite team is Real Madrid", "I'm going to study engineering in London next year inshallah", "I hate when you say sir all the time"], [], [["madrid"], ["engineering"], ["sir"]], []),
 (["I was thinking um the the thing with the blue one", "I got a seven in the mock", "I'm revising for my mocks until the 20th of January"], [], [], ["blue"]),
]
def run(case):
    said, known, want, never = case
    d = Path(tempfile.mkdtemp()); cfg2 = load_config(); cfg2.codex["workspace"] = str(d)
    m = make_memory(cfg2, services.ask_fn(cfg2.raw["memory"], "memory"), Notes(d / "notes.md"))
    from jarvis.memory import Fact
    m.facts = [Fact(k, time.time()) for k in known]
    for s in said: m.after({"text": s, "route": "chat", "reply": "ok"})
    t = time.time(); n = m.learn(); t = time.time() - t
    low = [f.text.lower() for f in m.facts]
    ok = all(any(all(w in f for w in ws) for f in low) for ws in want) and not any(w in f for w in never for f in low) and not m.waiting
    return ok, t, [(f.text, f.until) for f in m.facts], m.handle("what do you know about me?")
with ThreadPoolExecutor(3) as ex:
    res = list(ex.map(run, CASES))
for (said, *_), (ok, t, facts, told) in zip(CASES, res):
    print("OK " if ok else "BAD", f"{t:.1f}s", said, "->", facts, "|", told)
# used without being asked, and kept out of an email
d = Path(tempfile.mkdtemp()); cfg.codex["workspace"] = str(d); cfg.router["mode"] = "rules"
from jarvis.memory import Fact, Memory
from jarvis.router import Decision
b = Brain(cfg, ask=nogpt, claude=claude, actions=None, notes=Notes(d / "notes.md"))
m = Memory(d / "m.json"); m.facts = [Fact(x, 0) for x in ("I play padel on Sundays and Tuesdays", "I don't eat meat", "I prefer short answers")]
b.use_memory(m)
for q, r in (("Suggest one dinner I could cook tonight.", "chat"), ("Which evenings this week am I usually busy?", "chat"), ("How tall is Everest?", "chat"),
             ("Do you remember what I play?", "chat"), ("Write a short email to Mr Haddad asking for an extension on the lab report", "writing")):
    dec = Decision(r, "test", service="Claude"); print(f"\nQ: {q}\nA: {b.answer(q, dec).text}")
claude.close()
