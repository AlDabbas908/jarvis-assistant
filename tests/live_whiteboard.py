"""The whiteboard with the real models: does a right drawing come out, and what does he say with it?

Nothing is said aloud or shown. Not run by pytest: it needs the Claude and ChatGPT sign-ins.

    python tests/live_whiteboard.py                  on Claude
    python tests/live_whiteboard.py --chatgpt        on ChatGPT
    python tests/live_whiteboard.py ceiling car      only the talks with these words in them
    python tests/live_whiteboard.py --save=out.json  keeps the cards, to be looked at (?demo=board draws one)
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT)]
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.hud.stage import Stage
from jarvis.main import NullBus

# Each is one conversation. What follows a request: the kind of drawing, and what has to be in its set-up.
TALKS = [
    [("Explain how a price ceiling works", "economics", "price ceiling"), ("What if supply is very inelastic?", "economics", "supply inelastic")],
    [("Why does a tax on cigarettes fall mostly on smokers?", "economics", "demand inelastic")],
    [("Explain what happens when oil prices go up, in AD AS", "economics", "sras left"), ("And if the government responds with fiscal stimulus?", "economics", "ad right")],
    [("Draw a monopoly and show me the welfare loss", "economics", "monopoly")],
    [("Explain the negative externality of driving petrol cars", "economics", "externality")],
    [("How does a tariff on steel work?", "economics", "tariff")],
    [("What happens to the exchange rate when interest rates rise in the US?", "economics", "demand right")],
    [("A 5 kilo block sits still on a 30 degree slope. Draw the forces and find the friction.", "forces", "friction")],
    [("Draw the forces on a car that's braking", "forces", "sketch")],
    [("Sketch the graph of y = x cubed minus 3x and show me the turning points", "graph", "max")],
    [("I throw a ball straight up at 20 metres per second. Draw its height against time and explain it.", "graph", "curve")],
    [("Show me the area under y = x squared from 0 to 3", "graph", "area")],
    [("Explain photosynthesis", "process", "->")],
    [("Draw the cell cycle", "process", "cycle")],
    [("Draw a detailed diagram of the human heart with every valve in place", "", "")],
]


def talk(turns, service):
    cfg = load_config()
    cfg.raw["pipelines"] = {"enabled": False}
    brain, out = Brain(cfg, weather=None), []
    brain.show_on(Stage(NullBus()))
    for text, kind, needs in turns:
        started, d = time.time(), brain.route(text)
        got = {"asked": text, "fine": False, "refused": [], "plan": {}, "said": "", "card": None, "model": d.route}
        out.append(got)
        if d.route != "board":
            continue
        d.service = service
        try:
            r = brain.answer(text, d)
        except Exception as e:
            got["said"] = repr(e)
            continue
        log = r.details["board"]
        plan = json.loads(log["plan"]) if "plan" in log else {}
        got |= {"fine": bool(plan) and (not kind or plan["kind"] == kind and needs in " ".join(plan["setup"]).lower()), "seconds": round(time.time() - started, 1),
                "model": r.model, "refused": log.get("refused", []), "plan": plan, "plans": log.get("plans"), "said": r.spoken, "card": r.card}
    brain.services.close()
    return out


def main(args):
    service = "ChatGPT" if "--chatgpt" in args else "Claude"
    save = next((a[7:] for a in args if a.startswith("--save=")), "")
    words = [a.lower() for a in args if not a.startswith("--")]
    talks = [t for t in TALKS if not words or any(w in t[0][0].lower() for w in words)]
    with ThreadPoolExecutor(5) as pool:
        got = [x for turns in pool.map(lambda t: talk(t, service), talks) for x in turns]
    for x in got:
        print(f"{'>' if x['fine'] else 'XX'} {x['asked']}  [{x['model']}, {x.get('seconds')}s, {x['plan'].get('kind')}]\n   {x['said']}")
        print(f"   set-up: {x['plan'].get('setup')}\n   claims: {x['plan'].get('claims')}")
        for r in x["refused"]:
            print(f"   REFUSED: {r}")
    print(f"\n{sum(x['fine'] for x in got)} of {len(got)} as they should be, {sum(bool(x['refused']) for x in got)} sent back.")
    if save:
        Path(save).write_text(json.dumps(got), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1:])
