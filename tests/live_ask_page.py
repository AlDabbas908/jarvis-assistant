"""Reads the web page in the browser in front, as "which of these has the longest battery?" does, and prints it as he sees it. With a question it asks a model and marks the answer.

    python tests/live_ask_page.py ["which of these has the longest battery?"]

Without a question nothing is pressed and nothing leaves the computer. With one, the page's words go to the model, and the tab goes to the same address with the marks behind the #."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.ask_page import Ask, read_front
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.page_lines import mark


def main(question: str = ""):
    brain = Brain(load_config())
    began = time.time()
    got = read_front(brain.actions.pc)
    if not got:
        return print("No web page in front.")
    title, lines, more = got
    shown = [i for i, x in enumerate(lines) if x.shown]
    print(f"{title}: {len(shown)} lines to go through of {len(lines)}{', and there was more' if more else ''}, in {time.time() - began:.1f} s. Address: {brain._page_in_front()[0]}")
    print("\n".join(f"  [{i}] {lines[i].text[:110]}   {'' if mark(lines, i) else '(could not be marked)'}" for i in shown[:60]))
    if question:
        began = time.time()
        print(f"\n{brain.ask_page.answer(Ask(question, True))}\n{(brain.ask_page.card or {}).get('text', '')}\n({time.time() - began:.1f} s)")


if __name__ == "__main__":
    main(*sys.argv[1:2])
