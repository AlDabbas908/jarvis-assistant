"""Review every new write, even one added to a function already in the table.

Include intermediate writes, Jarvis's private state and in-memory streams too.
Guessing whether an argument is a user path would let new writers slip through.
"""
import ast
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "jarvis"
TABLE = Path(__file__).with_name("file_writers.tsv")
SHARED = {"write", "writing", "write_in", "copy", "staged", "publish", "temporary", "sync", "claim"}
METHODS = {
    "write", "writelines", "writestr", "writeframes", "writeframesraw", "write_text", "write_bytes", "touch", "hardlink_to", "symlink_to",
    "SaveAs", "SaveAsFile", "SaveCopyAs", "ExportAsFixedFormat", "savez", "savez_compressed",
    "tofile", "extractall", "extract", "savefig", "save_as", "save_to_file", "Workbook",
    "mkstemp", "NamedTemporaryFile", "copyfile", "copy2", "copyfileobj", "copytree", "publish",
}
FUNCTIONS = {
    "shutil.copy", "shutil.move", "shutil.make_archive", "shutil.unpack_archive", "os.link",
    "os.replace", "os.rename", "os.write", "os.truncate", "os.creat", "os.symlink", "os.open",
    "pickle.dump", "json.dump", "yaml.safe_dump", "yaml.dump", "numpy.save", "np.save",
}
OPEN = {"open", "fdopen", "ZipFile", "GzipFile"}
NAMES = METHODS | SHARED | OPEN | {"Save", "save", "replace", "rename"} | {f.split(".")[-1] for f in FUNCTIONS}


def operation(call, aliases):
    fn = call.func
    if isinstance(fn, ast.Name):
        name = aliases.get(fn.id, fn.id)
        leaf = name.split(".")[-1]
    elif isinstance(fn, ast.Attribute) and fn.attr in NAMES:
        leaf = fn.attr
        prefix = aliases.get(fn.value.id, fn.value.id) if isinstance(fn.value, ast.Name) else ""
        name = f"{prefix}.{leaf}"
    else:
        return
    if name.startswith("jarvis.file_io."):
        name = name.removeprefix("jarvis.")
    if name.startswith("file_io.") and leaf in SHARED:
        return name
    if name == "os.open":
        flags = call.args[1] if len(call.args) > 1 else next((kw.value for kw in call.keywords if kw.arg == "flags"), None)
        if isinstance(flags, ast.Attribute) and flags.attr == "O_RDONLY":
            return
    if name in FUNCTIONS:
        return name
    if leaf in METHODS:
        return leaf
    if leaf in OPEN:
        # open(path, mode), Path.open(mode), ZipFile(path, mode), or keyword mode.
        at = 0 if leaf == "open" and isinstance(fn, ast.Attribute) and name not in {
            "io.open", "builtins.open", "av.open", "wave.open", "gzip.open", "bz2.open", "lzma.open", "codecs.open"
        } else 1
        mode = next((kw.value for kw in call.keywords if kw.arg == "mode"), call.args[at] if len(call.args) > at else None)
        if mode is None:
            return
        if isinstance(mode, ast.Constant):
            return leaf if isinstance(mode.value, str) and set(mode.value) <= set("waxrbt+") and set(mode.value) & set("wax+") else None
        # Also catch modes supplied by variables. Disregard known image readers and browser controls.
        if name not in {"Image.open", "webbrowser.open", "browser.open", "page.open"}:
            return leaf
    if isinstance(fn, ast.Attribute) and leaf in ("replace", "rename") and (len(call.args) == 1 and not call.keywords or any(k.arg == "target" for k in call.keywords)):
        return leaf
    if leaf in {"Save", "save"} and (call.args or call.keywords):
        return leaf


class Writers(ast.NodeVisitor):
    def __init__(self):
        self.scope, self.found, self.aliases = [], Counter(), {}

    def visit_Import(self, node):
        for item in node.names:
            if item.asname:
                self.aliases[item.asname] = item.name

    def visit_ImportFrom(self, node):
        module = (node.module or "").split(".")[-1]
        for item in node.names:
            if module in {"file_io", "shutil", "os", "tempfile", "io", "zipfile"}:
                self.aliases[item.asname or item.name] = f"{module}.{item.name}"
            elif item.name == "file_io":
                self.aliases[item.asname or item.name] = item.name

    def visit_FunctionDef(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_ClassDef = visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Call(self, node):
        if op := operation(node, self.aliases):
            self.found[".".join(self.scope) or "module", op] += 1
        self.generic_visit(node)


def sites(code):
    visitor = Writers()
    visitor.visit(ast.parse(code))
    return visitor.found


def inventory():
    for path in sorted(ROOT.rglob("*.py")):
        found = sites(path.read_bytes())
        scopes = {}
        for (scope, op), n in sorted(found.items()):
            scopes.setdefault(scope, []).append(op if n == 1 else f"{op}*{n}")
        for scope, ops in scopes.items():
            yield "\t".join((path.relative_to(ROOT).as_posix(), scope, " ".join(ops)))


def test_all_writers_are_accounted_for():
    rows = [line for line in TABLE.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    actual = list(inventory())
    new = sorted(set(actual) - set(rows))
    assert not new, "Review these writers for staged output and failure tests before listing them:\n" + "\n".join(new)
    assert actual == rows


def test_an_extra_write_in_a_known_function_is_detected():
    code = """from shutil import copy as duplicate
def export(path):
    path.write_bytes(b'x')
    path.write_bytes(b'y')
    duplicate(path, 'x')
    with open('x', mode='wb') as f:
        f.write(b'z')
    path.open('r+')
    path.open('rb')
    file_io.write(path, b'done')
"""
    assert sites(code) == {("export", op): n for op, n in {
        "write_bytes": 2, "shutil.copy": 1, "open": 2, "write": 1, "file_io.write": 1,
    }.items()}
