"""Find stranded failure lines, including on the phone, in the quick box and in native windows.

Run from the root with python tests/test_failure_lines.py. The list is deliberately reviewable. Each addition
should have a next step of its own. A shared ending belongs here only if Jarvis
actually adds it at delivery. {} stands for a value, never a sample of user data.
"""
import ast
from collections import Counter
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jarvis import failures, failure_words

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "docs" / "failure-lines.txt"
# In addition to the phrases recognised at delivery, look for terse labels, partial lines
# assembled later, and errors caught by the page itself (which never go through Python).
EXTRA = re.compile(
    r"\b(?:something went wrong|went wrong on the way|didn't work|could not|cannot|unable to|"
    r"not enough|no luck|gave up|not available|not working yet|no (?:internet|connection)|"
    r"too (?:long|large|big|short)|too many|is missing or empty|"
    r"couldn.t|can.t|failed|wouldn't (?:send|open|save|close|move)|isn't supported|not supported|denied|"
    r"I (?:lost|didn't (?:get|understand|recognise|finish|find|catch|hear)|wasn't able|ran out of)|"
    r"problem (?:opening|loading)|trouble (?:getting|opening|reading)|"
    r"(?:an? |unexpected )failure|couldn’t|can’t|it didn’t work|unavailable|(?:unexpected|unknown|an|internal|connection|network) error)\b", re.I)
# Labels or halves of a line with the remedy alongside, not a reason for a whole file to be exempt.
BESIDE = {
    ("mac/app/LittleApp.swift", r"\(name) can't open"): "Part of it is missing. Ask Jarvis to make it an app again.",
    ("reports.py", "Something went wrong with Jarvis"): "Fallback title of a report draft. Review it before approving.",
    ("memory.py", "I couldn't save that memory. {}"): "File error and its next step",
    ("pipelines.py", "I couldn't save the routine. {}"): "File error and its next step",
    ("corrections.py", "I couldn't save the correction. {}"): "File error and its next step",
    ("taste.py", "I couldn't save your preferences. {}"): "File error and its next step",
    ("taste.py", "I couldn't read your preferences. {}"): "Check your settings",
    ("supervisor.py", "That version didn't work, so I'm putting the one before back. {}"): "Updater console. Rolls back automatically",
    ("supervisor.py", "That didn't go to plan either: {}"): "Updater console. Restarts with the files still there",
    ("brain.py", "{} isn't available, so I asked {}. {}"): "The other service answered",
    ("services.py", "{} isn't available, so I asked {}."): "The other service answered",
    ("hud/static/hud.js", "Lost touch with ${hud.name}"): "If this stays, start me again from my icon",
    ("welcome/page/setup.js", "Not connected"): "Connect",
    ("hud/static/helpers.js", "Failed"): "See the reason on the job card",
    ("welcome/page/setup.js", "Not working yet"): "Try again",
    ("hud/static/phone/phone.js", "Timed out"): "The microphone took too long. Type below",
    ("hud/static/phone/scan.js", "How tall is it, in centimetres? A film doesn't show that."): "Enter the height",
    ("hud/static/known.js", "I couldn't look just now."): "Try again",
}
# User choices, demonstrations, security disclosures and an empty panel.
NOT_FAILURES = {
    ("faults.py", "Error"),  # fallback category, never read
    ("in_public.py", "Error"),
    ("hud/static/demo.js", "Scripts, formulas and fixing what doesn't run"),
    ("hud/static/demo.js", "These won't go off."),
    ("hud/static/phone/remote.js", "This ${IT} can't do that"),
    ("hud/static/phone/remote.js", "That doesn't work"),
    ("hud/static/guard.js", "Four to eight digits. It calls me off when I can't hear you."),
    ("hud/static/gadgets.js", "It keeps what you type, on this computer. It can't open your files or anything on the internet."),
    ("hud/static/panels.js", "Nothing to read yet."),
}
QUOTED = re.compile(r'''"((?:\\.|[^"\\])*)"|`((?:\\.|[^`\\])*)`|(?<!\w)'((?:\\.|[^'\\])*)'(?!\w)''')
SPOKEN = {"CannotRead", "NotSignedIn", "NotLinked", "NotThere", "NotAnApp", "Refused", "PhoneError",
          "Cannot", "Impossible", "_Say", "BoxProblem", "AttachmentError", "ActionError", "NotSent", "CantDo", "CannotDelete", "CantOpen", "NotAllowed"}


def python_lines(source):
    """Whole f strings, including constants folded over multiple lines. Don't run the code."""
    tree = ast.parse(source)
    parent = {child: n for n in ast.walk(tree) for child in ast.iter_child_nodes(n)}
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            line = "".join(s.value if isinstance(s, ast.Constant) else "{}" for s in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            line = node.value
        else:
            continue
        p = parent.get(node)
        if isinstance(p, (ast.JoinedStr, ast.Expr, ast.Compare, ast.MatchValue, ast.Subscript)):
            continue
        if isinstance(p, ast.Dict) and node in p.keys:
            continue
        if isinstance(p, ast.Call):
            name = getattr(p.func, "id", "") or getattr(p.func, "attr", "")
            if name == "print" and line.lstrip().startswith(("I ", "That ", "The ", "Couldn't ", "Something went wrong")):
                yield node.lineno, line, "console"
                continue
            if name in ("print", "compile", "search", "match", "fullmatch", "sub", "log", "debug", "startswith", "endswith"):
                continue
            if name in SPOKEN and p.args and node is p.args[0] and not line.startswith(("/", "http")):
                yield node.lineno, line, "action"
                continue
        if isinstance(p, ast.Assign) and any(isinstance(t, ast.Name) and t.id.endswith(("PROMPT", "RULES", "SCHEMA")) for t in p.targets):
            continue
        if not any(s in line for s in ("(?", "\\b", "://", "```")) and not line.lstrip().startswith(("[", "- ")):
            yield node.lineno, line, "python"


def screen_lines(source):
    for i, row in enumerate(source.splitlines(), 1):
        if row.strip().startswith(("//", "/*", "*")):
            continue
        for m in QUOTED.finditer(row):
            yield i, next(s for s in m.groups() if s is not None), "screen"
        for m in re.finditer(r">([^<>{}]+)<", row):
            yield i, m[1], "screen"


def inventory():
    for path in sorted((ROOT / "jarvis").rglob("*")):
        if path.suffix not in (".js", ".html", ".swift", ".py"):
            continue
        source = path.read_text(encoding="utf-8")
        lines = python_lines(source) if path.suffix == ".py" else screen_lines(source)
        for n, text, kind in sorted(lines):
            line = " ".join(text.split())
            if not line or len(line) > 500:
                continue
            if (kind == "python" and not line[0].isupper() and not line.startswith(("{", "…", "\\"))
                    and not line.lower().startswith(("i can't ", "i couldn't ", "something went wrong", "that didn't work", "it failed."))):
                continue
            if kind == "screen" and not line[0].isupper() and not line.startswith(("{", "…", "\\", "${")) and not line.endswith((".", "!")):
                continue
            if not (line in ("Error", "Failed", "Not found") or kind == "action" or EXTRA.search(line) or failures._FAILURE.search(line) or line in failures.file_io.MESSAGES.values()):
                continue
            if line.startswith(("<", "|", ': ""}')):
                continue
            relative = path.relative_to(ROOT / "jarvis").as_posix()
            if (relative, line) not in NOT_FAILURES:
                yield relative, n, line, kind


def check(path, line, kind):
    """Return the full next step or an empty string for an unhandled failure."""
    if step := BESIDE.get((path, line)):
        return step
    if failures._STEP.search(line.replace("’", "'")):
        return "in line"
    if kind in ("screen", "console"):
        return ""
    problem = failures.recognise(line, failed=kind == "action")
    spoken = failures.advised(line, problem)
    if spoken != line and failures._STEP.search(spoken):
        return spoken[len(line.rstrip(" .")):].strip(". ") if spoken.startswith(line.rstrip(" .")) else spoken
    return ""


def report():
    for path, n, line, kind in inventory():
        step = check(path, line, kind)
        yield path, n, line, step


    # These standalone translations are used when the interpreter itself cannot
    # sign in. A reason must have a second sentence, even without the service.
    source = (ROOT / "jarvis" / "failure_words.py").read_text(encoding="utf-8").splitlines()
    for key, words in failure_words.LINES.items():
        if key == "check":  # a replacement ending, never a failure on its own
            continue
        for code, line in zip(failure_words.LANGUAGES, words, strict=True):
            n = next(i for i, row in enumerate(source, 1) if line in row)
            _, _, ending = line.rpartition(". ")
            yield "failure_words.py", n, line, f"{code} {ending}" if ending and ending != line else ""


def problems(rows, reviewed):
    """Don't grandfather a new bare line, even if a generic ending would be added."""
    for path, n, line, step in rows:
        if step == "in line" and "something went wrong" not in line.lower():
            continue
        key = (path, line, step)
        if not step or reviewed[key] < 1:
            yield f"{path}:{n}  {line}"
        reviewed[key] -= 1


def test_failure_lines_have_a_next_step():
    reviewed = Counter()
    for row in LIST.read_text(encoding="utf-8").splitlines():
        if row and not row.startswith("#"):
            where, line, step = row.split("\t")
            reviewed[where.rsplit(":", 1)[0], line, step] += 1
    missing = list(problems(report(), reviewed))
    assert not missing, "Give the cause and one thing to try:\n" + "\n".join(missing)


def test_even_a_second_copy_of_a_bare_line_needs_a_remedy():
    for read, sample in [
        (python_lines, """return "Something went " "wrong." """),
        (python_lines, """raise ActionError("The lights are off.")"""),
        (python_lines, """return f"I couldn't open {name}." """),
        (screen_lines, """show("Failed.")"""),
        (screen_lines, """say(`I can't see ${name}.`)"""),
        (screen_lines, """<span>That didn't work.</span>"""),
    ]:
        n, line, kind = next(read(sample))
        assert kind == "action" or EXTRA.search(line) or failures._FAILURE.search(line)
        step = check("example", line, kind)
        rows = [("example", n, line, step)] * 2
        assert list(problems(rows, Counter({("example", line, step): 1})))
    assert check("phone.js", "No connection. Check your Wi-Fi.", "screen") == "in line"


if __name__ == "__main__":
    print("# Failure lines and next steps. Locations are relative to jarvis/.")
    print("# Includes fragments and status labels. {} marks an inserted value.")
    print("# For offline translations the final column gives the language and last sentence.")
    print("# The last column shows a shared ending, a nearby control or a step already in the line.")
    for path, n, line, step in report():
        print(f"{path}:{n}\t{line}\t{step or '???'}")
