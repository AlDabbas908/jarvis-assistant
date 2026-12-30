"""A new entry, card, page, announcement or delivery site needs a guest decision.

Compare the independent undo audit and source locations to the reviewed list,
not to a list obtained from the same build. Duplicate calls count separately.
"""
import ast
import re
from collections import Counter
from pathlib import Path

from jarvis.deeds_kept import HOW
from jarvis.hud import _PUBLIC
from test_undo_inventory import actions

ROOT = Path(__file__).resolve().parents[1]
REVIEWED = ROOT / "docs" / "guest-access.txt"


class Surfaces(ast.NodeVisitor):
    def __init__(self, path):
        self.path, self.scope, self.found = path, [], []

    def visit_FunctionDef(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

    def note(self, kind, name):
        self.found.append(f"{kind} {self.path} {'.'.join(self.scope) or '-'} {name}")

    def visit_Call(self, node):
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        keywords = {k.arg: k.value for k in node.keywords}
        if name in ("announce", "say", "speak", "tell", "notify", "banner", "alert", "aloud", "buzz", "speak_now", "_say_private"):
            why = keywords.get("why")
            tag = ast.unparse(why) if why else ""
            self.note("delivery", (name + " " + tag).strip())
        if name == "_ask":
            self.note("confirmation", name)
        if name in ("publish", "put_up", "project", "renew", "show_card"):
            key = keywords.get("key") or keywords.get("kind")
            if not key and name in ("publish", "renew") and node.args:
                key = node.args[0]
            self.note("display", name + (" " + key.value if isinstance(key, ast.Constant) and isinstance(key.value, str) else ""))
        if name == "dict" and ("title" in keywords or "text" in keywords):
            self.card(keywords)
        self.generic_visit(node)

    def card(self, fields):
        for attr in ("kind", "key"):
            v = fields.get(attr)
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                self.note("card", attr + " " + v.value)

    def visit_Dict(self, node):
        fields = {k.value: v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant)}
        if "title" in fields or "text" in fields:
            self.card(fields)
        self.generic_visit(node)


def inventory():
    for family, names in {**actions(), "undo": HOW}.items():
        for name in names:
            yield f"action {family} {name}"
    for event, fields in _PUBLIC.items():
        yield "event " + " ".join((event, *fields))
    folder = ROOT / "jarvis"
    for path in folder.rglob("*"):
        name = path.relative_to(folder).as_posix()
        if path.suffix == ".py":
            sites = Surfaces(name)
            sites.visit(ast.parse(path.read_text(encoding="utf-8")))
            yield from sites.found
        elif path.suffix in (".html", ".js", ".swift"):
            yield "page " + name
            if path.suffix == ".html":
                for panel in re.findall(r'<(?:main|dialog|section)\b[^>]*\bid="([^"]+)"', path.read_text(encoding="utf-8")):
                    yield f"panel {name} {panel}"


def test_every_guest_surface_has_a_decision():
    listed = {}
    for row in REVIEWED.read_text(encoding="utf-8").splitlines():
        if row and not row.startswith("#"):
            policy, count, site = row.split(" ", 2)
            assert policy in {"owner", "curtain", "public", "proof", "held", "running", "alarm", "setup"}
            assert site not in listed
            listed[site] = int(count)
    actual = Counter(inventory())
    assert actual == listed, ("needs a decision", actual - Counter(listed), "removed", Counter(listed) - actual)


def test_new_announcement_even_in_an_existing_function_is_visible():
    sites = Surfaces("example.py")
    sites.visit(ast.parse('def done():\n announce(line)\n announce(line)\n stage.put_up(title, line, key="another")'))
    assert sites.found == ["delivery example.py done announce"] * 2 + ["display example.py done put_up another"]
