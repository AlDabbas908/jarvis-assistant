"""Making a vault with the real models: are the notes right, and does each point come from the passage it names?

The material is made up, so whatever isn't in it was invented by the model. All in a temporary folder, nothing is said aloud or
opened. Not run by pytest: it needs the ChatGPT sign-in, or Claude's with --claude. A few requests, on your plan.

    python tests/live_vaults.py              on ChatGPT
    python tests/live_vaults.py --claude     on Claude
    python tests/live_vaults.py --show       prints the notes too
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from jarvis.config import load_config
from jarvis.vault_index import Library
from jarvis.vault_maker import VaultMaker
from test_vault_maker import pdf, slides

CELLS = """# The glimmer membrane
The glimmer membrane surrounds every plimmer cell. It is made of two layers of zorblipids, and lets water through but not salt.
It is 7 nanometres thick, and was first drawn by Ada Quill in 1931.

# Pumps
Salt only crosses the glimmer membrane through a pump called the Tarn gate, which uses one unit of plimmerose for every 3 salt ions.
The Tarn gate stops working below 4 degrees Celsius.

# Making energy
Plimmer cells take in blue light and turn it into plimmerose. This is called luxation. It happens in a green sac, the luxosome.
Luxation needs carbon dioxide and gives off nitrogen.
"""
LEAVES = ["Luxation: class notes. Luxation has two stages. The bright stage needs blue light and takes 2 seconds. The dim stage needs no light and takes 40 seconds.",
          "The rate of luxation rises with light until 600 lux, and then stays level because the dim stage is the limit. Above 45 degrees Celsius the luxosome breaks up and the rate falls to nothing."]
SLIDES = ["Brindase", "Brindase is the enzyme that joins carbon dioxide to plimmerose in the dim stage. It works best at 38 degrees Celsius and pH 6.5.",
          "Lead blocks brindase for good, by sticking to its active site. Extra carbon dioxide does not undo this."]
LATER = "# The Tarn gate and poisons\nThe toxin morvine holds the Tarn gate open, so salt floods in and the cell bursts within 9 minutes. An extract of fennick bark closes it again.\n"
# What the notes have to say, and which file has to be named beside it.
FACTS = [(r"7 (?:nm|nanomet)", "Cells"), (r"Quill", "Cells"), (r"\b(?:3|three) salt", "Cells"), (r"40 s", "Leaves"), (r"600 lux", "Leaves"), (r"6\.5", "Enzymes"), (r"\blead\b", "Enzymes")]
MINE = "\nMy own line, which has to stay: ask about the gate.\n"


def wait(it, seconds=600):
    end = time.time() + seconds
    while it.busy() and time.time() < end:
        time.sleep(0.2)
    return it.jobs[-1]


def lines(vault: Path) -> list[str]:
    return [line for p in sorted((vault / "Topics").glob("*.md")) for line in p.read_text(encoding="utf-8").splitlines()]


def missing(vault: Path, facts) -> list[str]:
    return [f"{fact} (from {name})" for fact, name in facts if not any(re.search(fact, s, re.I) and name in s for s in lines(vault))]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    at, cfg = Path(tempfile.mkdtemp(prefix="live-vaults-")), load_config()
    build = cfg.raw["vaults"]["build"]
    if "--claude" in sys.argv:
        from jarvis.claude_backend import ClaudeCode

        model, how = ClaudeCode(workdir=at / "work", timeout=300), build["claude"]
    else:
        from jarvis.codex_server import CodexServer

        model, how = CodexServer(workdir=at / "work", command=cfg.codex.get("command", "codex"), timeout=300), build
    took = []

    def ask(prompt, **kw):
        start = time.time()
        answer = model(prompt, model=how["model"], effort=how["effort"], **kw)
        took.append(round(time.time() - start, 1))
        if "--show" in sys.argv:
            print("related:", json.loads(answer).get("related", "(sorting)"))
        return answer

    notes, wrong = at / "Cell notes", []
    notes.mkdir()
    (notes / "Cells.md").write_text(CELLS, encoding="utf-8")
    pdf(notes / "Leaves.pdf", LEAVES)
    slides(notes / "Enzymes.pptx", SLIDES)
    vaults = at / "vaults"
    it = VaultMaker(ask, path=at / "jobs.json", folder=vaults, library=Library(at / "index.db", [], own=vaults))
    try:
        print(it.handle(f"Build me a vault for Biology from {notes}"))
        job, vault = wait(it), vaults / "Biology"
        print(job["state"], took, it._tell(job))
        wrong += [] if job["state"] == "done" else ["the vault wasn't finished"]
        wrong += [f"missing, or without its source: {m}" for m in missing(vault, FACTS)]
        wrong += [f"no source: {s}" for s in lines(vault) if s.startswith("- ") and "](../Course%20Files/" not in s]

        many = list((vault / "Topics").glob("*.md"))
        wrong += [] if len(many) < 2 or any("[[" in s and "[[Home]]" not in s or s.count("[[") > 1 for s in lines(vault)) else ["no topic leads to another"]

        changed = next(iter(sorted((vault / "Topics").glob("*.md"))))
        changed.write_text(changed.read_text(encoding="utf-8") + MINE, encoding="utf-8")
        before = {p.name: p.read_text(encoding="utf-8").splitlines() for p in (vault / "Topics").glob("*.md")}
        (at / "Poisons.md").write_text(LATER, encoding="utf-8")
        took.clear()
        print(it.handle(f"Add {at / 'Poisons.md'} to my Biology vault"))
        job = wait(it)
        print(job["state"], took, it._tell(job))
        wrong += [f"missing, or without its source: {m}" for m in missing(vault, [("morvine", "Poisons"), ("fennick", "Poisons")])]
        for name, old in before.items():
            now = iter((vault / "Topics" / name).read_text(encoding="utf-8").splitlines())
            wrong += [] if all(line in now for line in old) else [f"{name}: a line that was there has changed"]
        if "--show" in sys.argv:
            for p in sorted(vault.rglob("*.md")):
                if "Course Files" not in p.parts:
                    print(f"\n===== {p.relative_to(vault)}\n{p.read_text(encoding='utf-8')}")
    finally:
        if hasattr(model, "close"):
            model.close()
    print("\n".join(wrong) or "ALL RIGHT", f"\n{vaults}")
    return bool(wrong)


if __name__ == "__main__":
    sys.exit(main())
