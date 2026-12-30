"""Time a copy of Jarvis with an empty home and workspace. Only made-up sentences and measurements are kept.

    .venv/bin/python tools/speed.py .check/v102 . --json /tmp/speed.json
    .venv/bin/python tools/speed.py . --profiles /tmp/profiles

Each round rotates the checkouts. Each sample gets a fresh Python, with the same venv and warm bytecode.
Import and ready start just before importing main. Ready includes the normal Brain constructor, settings,
notes and reminders. Speech starts with recognised English text and ends at the first words handed to a
silent speaker. The model clock stops at the first backend call (including a router or planner). No device,
model, account, external process, window, service or live background monitor is started.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# Interleave easy local replies, ordinary questions, near misses and longer requests.
SENTENCES = (
    "what time is it", "why is the sky blue", "what day is it today", "how are clouds formed",
    "thank you", "what is the capital of Peru", "what is your name", "how many sides does a hexagon have",
    "tell me the time please", "why does bread rise when it is warm", "hello", "what is a leap year",
    "tell me a joke", "what makes a river curve before it reaches the sea", "how are you doing",
    "which is denser water or ice", "what's today's date", "why do lamps cast shadows",
    "good morning", "how do birds learn to sing", "say something funny", "why do some leaves change colour",
    "what's the time now", "what time does the sun reach its highest point and why does that vary with the season",
    "thanks a lot", "what is the difference between a comet and an asteroid",
    "who are you", "tell me about the history of glass in detail please",
    "what is the date", "why does a wooden spoon feel warmer than a metal spoon when both have spent the night in the same room",
    "are you there", "how does a sundial work at different latitudes and what goes wrong near the poles",
    "how are things", "how does a bicycle stay upright on a bend when the rider is leaning towards the ground",
    "introduce yourself", "why does the same hill look much steeper when viewed from the bottom than from the top",
    "what day is it", "which properties of a clay pot allow it to cool water in a hot room with the windows open",
    "nice one", "what would happen to the length of a day if a planet spun twice as quickly but kept the same orbit",
)


def prepare(checkout, copy):
    """Keep code and shipped assets separate from settings, accounts and anything kept in a checkout."""
    import compileall
    import shutil

    shutil.copytree(checkout / "jarvis", copy / "jarvis", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(checkout / "config.yaml", copy / "config.yaml")
    if not compileall.compile_dir(str(copy / "jarvis"), quiet=2):
        raise ValueError("Could not compile the checkout.")


def child(code, mode, seconds):
    import gc
    import random
    import psutil
    from _guard.rehearsal import fence

    folder = Path.cwd()
    proc = psutil.Process()
    fence(folder)
    sys.path.insert(0, str(code))
    random.seed(42)
    profile = None
    if mode == "cpu":
        import cProfile

        profile = cProfile.Profile()
        profile.enable()
    elif mode == "heap":
        import tracemalloc

        tracemalloc.start()

    def memory():
        gc.collect()
        info = proc.memory_info()
        if sys.platform == "win32":
            peak = info.peak_wset
        else:
            import resource

            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        return {"rss": info.rss / 2**20, "peak": peak / 2**20, "threads": proc.num_threads()}

    def heap():
        import tracemalloc

        stats = tracemalloc.take_snapshot().statistics("filename")
        return {"bytes": sum(s.size for s in stats), "largest": [(Path(s.traceback[0].filename).name, s.size) for s in stats[:20]]}

    base = set(sys.modules)
    start = time.perf_counter()
    from jarvis import main
    imported = time.perf_counter()
    imports = set(sys.modules) - base
    from jarvis import codex_server, config, supervisor
    from jarvis.cache import ResponseCache
    from jarvis.focus import make_focus
    from jarvis.hud import EventBus
    from jarvis.hud.stage import Stage
    from jarvis.notes import Notes
    from jarvis.reminders import Reminders

    config.ROOT = supervisor.ROOT = folder
    cfg = config.load_config(folder / "config.yaml")
    cfg.codex.update(enabled=True, app_server=True, workspace=str(folder / "workspace"))
    cfg.raw["notes_file"] = str(folder / "notes.md")
    cfg.raw["vaults"] = {**cfg.raw.get("vaults", {}), "folders": [str(folder / "notes")]}
    calls = []

    class Model:
        streams = True

        def __call__(self, prompt, **kw):
            at = time.perf_counter()
            props = (kw.get("output_schema") or {}).get("properties", {})
            kind = "router" if "route" in props else "plan" if "actions" in props else "answer"
            calls.append((at, kind, len(prompt)))
            line = {"router": '{"route":"chat","reason":"question"}',
                    "plan": '{"actions":[],"say":"All clear.","sign_as":"","tied":[],"later":{"what":"","tools":[]}}'}.get(kind, "That is a good example, sir.")
            if kw.get("on_text"):
                kw["on_text"](line)
            return line

    # Let Brain build the features it normally builds when it creates its own backend.
    codex_server.CodexServer = lambda **kw: Model()
    notes = Notes(folder / "notes.md")
    reminders = Reminders(folder / "workspace" / ".jarvis_reminders.json")
    brain = main.Brain(cfg, claude=None, notes=notes, context=main.make_context(None, notes),
                       cache=ResponseCache(folder / "workspace" / ".jarvis_cache.json"),
                       reminders=reminders, focus=make_focus(cfg, reminders))
    bus = EventBus()
    brain.show_on(Stage(bus))
    ready = time.perf_counter()
    modules = sorted(set(sys.modules) - base)
    result = dict(import_ms=(imported - start) * 1000, ready_ms=(ready - start) * 1000,
                  import_modules=len(imports), ready_modules=len(modules))
    names = {"imported": sorted(imports), "ready": modules}
    if mode == "modules":
        return names
    result.update(names)
    result["start"] = memory()
    if mode == "heap":
        result["heap_ready"] = heap()
    if profile:
        profile.disable()
        profile.dump_stats(str(folder / "startup.prof"))
        profile = cProfile.Profile()
        profile.enable()

    class Speaker:
        first = None

        def say(self, words, began=None, pace=1.0):
            for part in (words,) if isinstance(words, str) else words:
                if part and self.first is None:
                    self.first = time.perf_counter()

    turns = []
    for sentence in SENTENCES:
        speaker = Speaker()
        calls.clear()
        start = time.perf_counter()
        text = main._in_english(brain, main.known_as.heard(sentence))
        if brain.command(text):
            raise ValueError(f"Unexpected command: {sentence}")
        entry = main.respond(brain, speaker, text, bus, source="typed")
        if brain._ahead and brain._ahead.text == text:
            brain._ahead.answer()  # include speculative calls before starting the next sentence
        if not speaker.first or entry.get("error") or not entry.get("reply"):
            raise RuntimeError(f"Turn failed: {sentence}: {entry}")
        turns.append(dict(sentence=sentence, route=entry["route"], words_ms=(speaker.first - start) * 1000,
                          calls=[dict(kind=k, ms=(at - start) * 1000, chars=size) for at, k, size in sorted(calls)]))
    if profile:
        profile.disable()
        profile.dump_stats(str(folder / "turns.prof"))
    if mode == "heap":
        result["heap_after"] = heap()
    result["turns"] = turns
    result["after"] = memory()
    if seconds:
        wall, cpu = time.monotonic(), time.process_time()
        time.sleep(seconds)
        result["idle_pct"] = 100 * (time.process_time() - cpu) / (time.monotonic() - wall)
    return result


def sample(code, mode="measure", seconds=3, profiles=None):
    import shutil
    import subprocess
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        for name in ("workspace", "notes", "_guard"):
            (folder / name).mkdir()
        trusted = Path(__file__).resolve().parents[1] / "jarvis"
        for name in ("rehearsal.py", "fix_guard.py"):
            shutil.copyfile(trusted / name, folder / "_guard" / name)
        shutil.copyfile(code / "config.yaml", folder / "config.yaml")
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "LANG", "LC_ALL") if k in os.environ}
        env.update({k: str(folder) for k in ("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA")})
        env.update(PATH="", PYTHONHASHSEED="0", PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8")
        flags = ["-X", "importtime"] if mode == "imports" else []
        args = [sys.executable, "-B", *flags, str(Path(__file__).resolve()), "--child", str(code), mode, str(seconds)]
        p = subprocess.run(args, cwd=folder, env=env, capture_output=True, encoding="utf-8", timeout=180)
        if p.returncode:
            raise RuntimeError(p.stderr[-5000:])
        if profiles:
            profiles.mkdir(parents=True, exist_ok=True)
            if mode == "imports":
                (profiles / "imports.txt").write_text(p.stderr, encoding="utf-8")
            for path in folder.glob("*.prof"):
                shutil.copyfile(path, profiles / path.name)
        return json.loads(p.stdout)


def metrics(row):
    from statistics import median

    out = {k: row[k] for k in ("import_ms", "ready_ms", "import_modules", "ready_modules", "idle_pct")}
    for phase in ("start", "after"):
        out.update({phase + "_" + k: n for k, n in row[phase].items()})
    turns = row["turns"]
    # Include the first local answer separately so deferring work to it is visible.
    local = [r["words_ms"] for r in turns if not r["calls"]]
    out["first_local_ms"] = local[0]
    model = [r for r in turns if r["calls"]]
    for name, values in (("local_words_ms", local), ("first_model_ms", [r["calls"][0]["ms"] for r in model]),
                         ("model_words_ms", [r["words_ms"] for r in model])):
        out[name] = median(values)
        out[name + "_worst"] = max(values)
    calls = [c for r in model for c in r["calls"]]
    for kind in sorted({c["kind"] for c in calls}):
        out[kind + "_chars"] = median(c["chars"] for c in calls if c["kind"] == kind)
    out["total_prompt_chars"] = sum(c["chars"] for c in calls)
    return out


def main():
    import argparse
    import statistics
    import tempfile

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("checkout", nargs="+", type=Path)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--idle", type=float, default=3)
    parser.add_argument("--json", type=Path, help="All samples, including module names, individual sentences and calls")
    parser.add_argument("--profiles", type=Path, help="Collect separate import, CPU and allocation profiles")
    args = parser.parse_args()
    if args.runs < 1 or args.idle <= 0:
        parser.error("Use at least one round and a positive idle interval.")
    with tempfile.TemporaryDirectory() as tmp:
        codes = []
        for i, checkout in enumerate(args.checkout):
            code = Path(tmp).resolve() / str(i)
            prepare(checkout.resolve(), code)
            codes.append(code)
        rows = [[] for _ in codes]
        for run in range(args.runs):
            for j in range(len(codes)):
                i = (run + j) % len(codes)
                rows[i].append(sample(codes[i], seconds=args.idle))
        for i, group in enumerate(rows):
            print(args.checkout[i], "(median [min, max])")
            samples = list(map(metrics, group))
            for k in samples[0]:
                vals = [s[k] for s in samples]
                print(f"  {k:24} {statistics.median(vals):9.3f} [{min(vals):.3f}, {max(vals):.3f}]")
        if args.json:
            args.json.write_text(json.dumps(dict(zip(map(str, args.checkout), rows)), indent=2), encoding="utf-8")
        if args.profiles:
            for i, code in enumerate(codes):
                where = args.profiles / str(i)
                for mode in ("imports", "cpu", "heap"):
                    row = sample(code, mode, 0, where)
                    if mode == "heap":
                        sizes = {k: v for k, v in row.items() if k.startswith("heap")}
                        (where / "heap.json").write_text(json.dumps(sizes, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        from contextlib import redirect_stdout

        sys.path.insert(0, str(Path.cwd()))
        with open(os.devnull, "w") as sink, redirect_stdout(sink):
            result = child(Path(sys.argv[2]), sys.argv[3], float(sys.argv[4]))
        print(json.dumps(result))
    else:
        main()
