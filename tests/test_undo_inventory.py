"""The undo audit uses the live dispatchers, independently of their documentation."""
import ast
import re
from pathlib import Path

from jarvis.actions.runner import TOOLS
from jarvis.deeds_kept import HOW
from jarvis.guide import FEATURES
from jarvis.job_hands import HANDS
from jarvis.settings import PAGES

ROOT = Path(__file__).resolve().parents[1]
TABLE = ROOT / "docs" / "undo.md"


def posts(code):
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.FunctionDef) and node.name == "do_POST":
            for path in ast.walk(node):
                if isinstance(path, ast.Constant) and isinstance(path.value, str) and path.value.startswith("/api/"):
                    yield path.value[5:]


def buttons(code):
    for c in ast.walk(ast.parse(code)):
        if (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "get"
                and isinstance(c.func.value, ast.Dict) and c.args and "do" in ast.unparse(c.args[0])):
            yield from (k.value for k in c.func.value.keys if isinstance(k, ast.Constant))
        if isinstance(c, ast.Compare) and ast.unparse(c.left) in ("do", "sent.get('do')", "how", "action"):
            for value in ast.walk(c.comparators[0]):
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    yield value.value


def job_tools(code):
    for f in ast.walk(ast.parse(code)):
        if isinstance(f, ast.FunctionDef) and f.name in ("_tools", "_own"):
            for n in ast.walk(f):
                if isinstance(n, ast.Assign):
                    target = n.targets[0]
                    if isinstance(target, ast.Name) and target.id == "out" and isinstance(n.value, ast.Dict):
                        yield from (k.value for k in n.value.keys if isinstance(k, ast.Constant))
                    if isinstance(target, ast.Subscript) and ast.unparse(target.value) == "out" and isinstance(target.slice, ast.Constant):
                        yield target.slice.value


def actions():
    folder = ROOT / "jarvis"
    source = {p.relative_to(folder).as_posix()[:-3]: p.read_text(encoding="utf-8") for p in folder.rglob("*.py")}
    code = "\n".join(source.values())
    local = set(re.findall(r'''['"]local['"]:\s*['"](\w+)['"]''', code))
    local.update(re.findall(r'''_did\([^\n]*, ['"](\w+)['"]\)''', code))
    workers = {"Background"}
    classes = re.findall(r"^class (\w+)\((\w+)\):", code, re.M)
    while added := {k for k, base in classes if base in workers} - workers:
        workers.update(added)
    pages = {"phone_buttons", "phone_remote", "hud/window", "hud/__init__", "phone"}
    pages.update(k for k, v in source.items() if "def from_page(" in v)
    return {"tool": set(TOOLS), "instant": local, "guide": {f.key for f in FEATURES},
            "worker": workers - {"Background"}, "job": set(HANDS),
            "job_target": {f"{name}.{target}" for name, (_, _, targets) in HANDS.items() for target in targets or ()},
            "step": set(job_tools(source["errands"])) | set(job_tools(source["errand_hands"])),
            "desktop": set(posts(source["hud/__init__"])), "phone": set(posts(source["phone"])),
            "setting": {s.key for page in PAGES for s in page.settings},
            **{"button/" + key: values for key in sorted(pages) if (values := set(buttons(source[key])))}}


def test_no_unreviewed_action_or_unknown_undo():
    actual = actions()
    listed = {surface: set() for surface in actual}
    covered = set()
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| ") or line.startswith(("| Entry ", "| --- ")):
            continue
        surface, names, undo, limitation, tests = (x.strip() for x in line.strip("|").split("|"))
        assert limitation and names and tests
        for suite in tests.split():
            assert (ROOT / "tests" / f"test_{suite}.py").is_file(), (names, suite)
        for name in names.split():
            assert name not in listed[surface], (surface, name)
            listed[surface].add(name)
        for name in undo.split():
            if name not in ("read", "temporary", "external", "protected", "delegate"):
                assert name in HOW or name in ("screen", "signed_copy"), (surface, names, name)
                covered.add(name)
    for surface, found in actual.items():
        assert found == listed[surface], (surface, "review additions", found - listed[surface], "stale", listed[surface] - found)
    assert set(HOW) - covered == set()


def test_an_extra_button_or_job_is_visible():
    assert set(posts('def do_POST(self):\n if self.path == "/api/draw": pass')) == {"draw"}
    assert set(buttons('if do in ("stop", "resume"): pass')) == {"stop", "resume"}
    assert set(job_tools('def _tools():\n out = {"swap": 1}\n out["tick"] = 2')) == {"swap", "tick"}


def test_every_registered_undo_has_a_test_reference():
    recorded = []
    for line in TABLE.read_text(encoding="utf-8").splitlines():
        if line.startswith("* [test_"):
            suite = line.split("](", 1)[1].split(")", 1)[0]
            assert (TABLE.parent / suite).is_file()
            recorded.extend(re.findall(r"`(\w+)`", line))
    assert sorted(recorded) == sorted(HOW)
