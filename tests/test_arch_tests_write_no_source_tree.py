"""A test writes nothing into the repo's tree: its scratch goes under `tmp_path` or a temp directory.

A file a test makes beside the code is seen by every scan and every other suite running at the same moment (2026-12-04: any-plan's
scratch `rows_open_<pid>.py` was deleted between an arch scan's glob and its read and failed an unrelated test, now one run in several).
The check is static: a name built from `__file__` (directly or through other names in the same file) that a call writes, creates,
renames or deletes through. Each row is a file that does it on purpose, with the reason; a new one never joins.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING

from any_arch import Rule, check, plant, rows

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent
_METHODS = {"write_text", "write_bytes", "mkdir", "touch", "unlink", "rename", "replace", "rmdir", "symlink_to", "hardlink_to", "chmod"}
_OS = {"remove", "unlink", "rename", "replace", "rmdir", "removedirs", "makedirs", "mkdir", "symlink", "link", "truncate", "chmod"}
_SHUTIL_DEST = {"copy", "copy2", "copyfile", "copyfileobj", "copymode", "copystat", "copytree"}  # the destination (2nd argument) is written
_SHUTIL_ANY = {"move", "rmtree"}  # the source goes away too
_ROOT_NAMES = {"root", "repo_root", "repo", "here", "src", "tests_dir", "pkg_dir", "package_dir"}  # what an imported tree root is called


def _relative(node: ast.AST) -> bool:
    """A string literal naming a relative path: it lands in the working directory, which is the package's own folder."""
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and bool(node.value) and not node.value.startswith(("/", "~"))


def _call_from_tree(node: ast.Call, names: set[str]) -> bool:
    fn = node.func
    if (fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else "") == "Path" and node.args:
        return _relative(node.args[0]) or _from_tree(node.args[0], names)
    if isinstance(fn, ast.Attribute) and (fn.attr in {"cwd", "getcwd"} or _from_tree(fn.value, names)):
        return True
    return any(_from_tree(a, names) for a in node.args)


def _from_tree(node: ast.AST, names: set[str]) -> bool:
    """True when the path expression starts in the tree: `__file__`, the working directory, a relative `Path("x")` or a name bound there."""
    if isinstance(node, ast.Name):
        answer = node.id == "__file__" or node.id in names
    elif isinstance(node, ast.Attribute):
        answer = node.attr in {"cwd", "getcwd"} or _from_tree(node.value, names)
    elif isinstance(node, ast.Subscript):
        answer = _from_tree(node.value, names)
    elif isinstance(node, ast.BinOp):
        answer = _from_tree(node.left, names) or (not isinstance(node.op, ast.Div) and _from_tree(node.right, names))
    elif isinstance(node, ast.Call):
        answer = _call_from_tree(node, names)
    else:
        answer = any(_from_tree(c, names) for c in ast.iter_child_nodes(node))
    return answer


def _target(node: ast.AST, names: set[str]) -> bool:
    return _relative(node) or _from_tree(node, names)  # a bare relative literal as the argument of a sink is the working directory


def _bindings(node: ast.AST) -> list[tuple[ast.AST, ast.AST]]:
    """(target, value) pairs a statement binds: assignment, loop variable, `with ... as`, walrus."""
    if isinstance(node, ast.Assign):
        return [(t, node.value) for t in node.targets]
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return [(node.target, node.value)]
    if isinstance(node, ast.For | ast.AsyncFor):
        return [(node.target, node.iter)]
    if isinstance(node, ast.withitem) and node.optional_vars is not None:
        return [(node.optional_vars, node.context_expr)]
    if isinstance(node, ast.NamedExpr):
        return [(node.target, node.value)]
    return []


def _scope_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """The nodes of one scope: a function's own, or the module's outside every function."""
    todo = list(ast.iter_child_nodes(scope))
    while todo:
        node = todo.pop()
        yield node
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            todo.extend(ast.iter_child_nodes(node))


def _tree_names(scope: ast.AST, inherited: set[str]) -> set[str]:
    """Names this scope binds from the tree (or imports as a tree root), on top of the enclosing scope's, to a fixed point."""
    nodes = list(_scope_nodes(scope))
    names = set(inherited) | {
        a.asname or a.name
        for n in nodes
        if isinstance(n, ast.ImportFrom)
        for a in n.names
        if (a.asname or a.name).lstrip("_").lower() in _ROOT_NAMES
    }
    while True:
        before = len(names)
        for node in nodes:
            for target, value in _bindings(node):
                if _from_tree(value, names):
                    names.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
        if len(names) == before:
            return names


def _arg(call: ast.Call, position: int, name: str) -> ast.AST | None:
    return call.args[position] if len(call.args) > position else next((k.value for k in call.keywords if k.arg == name), None)


def _writing_mode(call: ast.Call, position: int) -> bool:
    """True unless the `mode` of an `open` is a constant that only reads (absent: reads)."""
    mode = _arg(call, position, "mode")
    if mode is None:
        return False
    return not (isinstance(mode, ast.Constant) and isinstance(mode.value, str) and not set(mode.value) & set("wax+"))


_SPAWN = {"run", "call", "Popen", "check_call", "check_output"}


def _method_writes(fn: ast.Attribute, call: ast.Call, names: set[str]) -> bool:
    owner = fn.value.id if isinstance(fn.value, ast.Name) else ""
    if owner == "shutil":
        targets = [_arg(call, 1, "dst")] if fn.attr in _SHUTIL_DEST else [*call.args] if fn.attr in _SHUTIL_ANY else []
        answer = any(t is not None and _target(t, names) for t in targets)
    elif owner == "os" and fn.attr in _OS:
        answer = any(_target(a, names) for a in call.args[:2])
    elif fn.attr == "open" and _from_tree(fn.value, names):  # Path.open(mode)
        answer = _writing_mode(call, 0)
    else:
        answer = fn.attr in _METHODS and _from_tree(fn.value, names)
    return answer


def _writes_tree(call: ast.Call, names: set[str]) -> bool:
    fn = call.func
    spawn = fn.attr if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "subprocess" else ""
    if spawn in _SPAWN or (isinstance(fn, ast.Name) and fn.id == "Popen"):  # a child run with the tree as its cwd may write there
        answer = any(k.arg == "cwd" and _from_tree(k.value, names) for k in call.keywords)
    elif isinstance(fn, ast.Attribute):
        answer = _method_writes(fn, call, names)
    else:
        answer = (
            isinstance(fn, ast.Name) and fn.id == "open" and bool(call.args) and _target(call.args[0], names) and _writing_mode(call, 1)
        )
    return answer


def _writes(source: Source) -> Iterator[Hit]:
    module = _tree_names(source.tree, set())
    scopes: list[tuple[ast.AST, set[str]]] = [(source.tree, module)]
    scopes += [(f, _tree_names(f, module)) for f in ast.walk(source.tree) if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef)]
    for scope, names in scopes:
        for node in _scope_nodes(scope):
            if isinstance(node, ast.Call) and _writes_tree(node, names):
                yield source.rel, node.lineno


_ALLOWED = {
    **rows(
        "kept: regenerates the golden files, only when the file is run as a script with --regen; never under pytest",
        ("packages/any-agent/tests/test_codex_events.py", 1),
    ),
    **rows(
        "kept: a read-only query (`mise which`) run from the tests folder, which holds the mise config; it writes nothing",
        ("packages/blueprint/tests/test_recipes.py", 1),
    ),
    **rows(
        "kept: the child loads `conftest.py` from the repo root as its cwd; the only thing it writes is its argument, under tmp_path",
        ("tests/test_hermetic_git_env.py", 1),
    ),
}

WRITES_TREE = Rule(
    "tests-write-no-source-tree",
    "write the scratch file under tmp_path, not beside the test",
    _writes,
    _ALLOWED,
    kinds=("kept",),
    scope=("packages/*/tests/**/*.py", "tests/**/*.py"),
)


def test_tests_write_into_the_tree_only_where_a_row_says_so() -> None:
    check(WRITES_TREE, _ROOT)


# (snippet, the line of it the sink is on)
_PLANTED = [
    ("ROWS.with_name('x').write_text('y')", 1),
    ("open(HERE / 'q', 'w')", 1),
    ("open(HERE / 'q', mode='a')", 1),
    ("(HERE / 'q').open('w')", 1),
    ("(HERE / 'q').open(mode='x')", 1),
    ("shutil.copy(tmp_path / 'a', HERE / 'b')", 1),
    ("shutil.copytree(tmp_path, dst=HERE / 'b')", 1),
    ("shutil.rmtree(HERE / 'b')", 1),
    ("shutil.move(HERE / 'a', tmp_path)", 1),
    ("os.remove(HERE / 'a')", 1),
    ("os.unlink(ROWS)", 1),
    ("os.rename(HERE / 'a', tmp_path / 'b')", 1),
    ("for p in HERE.glob('*.py'):\n    p.unlink()", 2),
    ("from tests.helpers import ROOT\nROOT.joinpath('a').write_text('y')", 2),
    ("with open(HERE / 'q', 'w') as f:\n    f.write('y')", 1),
    ("Path.cwd().joinpath('a').mkdir()", 1),
    ("Path('x').write_text('y')", 1),
    ("open('x', 'w')", 1),
    ("os.remove('x')", 1),
    ("subprocess.run(['git', 'init'], cwd=HERE)", 1),
    ("subprocess.Popen(['make'], cwd=Path.cwd())", 1),
]
_CLEAN = [
    "open(HERE / 'q').read()",
    "open(HERE / 'q', 'r')",
    "(HERE / 'q').open('rb')",
    "ROWS.read_text()",
    "(tmp_path / 'z').write_text('y')",
    "shutil.copy(HERE / 'a', tmp_path / 'b')",
    "os.remove(tmp_path / 'a')",
    "for q in tmp_path.glob('*'):\n    q.unlink()",
    "open('x')",
    "Path('x').read_text()",
    "subprocess.run(['git', 'init'], cwd=tmp_path)",
    "subprocess.run(['git', 'status'])",
    "(tmp_path / 'x').write_text('y')",
]


def test_each_planted_write_is_seen_and_a_read_or_a_tmp_write_is_not(tmp_path: Path) -> None:
    lines = [
        "import os",
        "import shutil",
        "import subprocess",
        "from pathlib import Path",
        "HERE = Path(__file__).parent",
        "ROWS = HERE / 'rows.py'",
    ]
    expected: list[int] = []
    for snippet, sink in _PLANTED:
        expected.append(len(lines) + sink)
        lines += snippet.split("\n")
    for snippet in _CLEAN:
        lines += snippet.split("\n")
    found = plant(WRITES_TREE, tmp_path, "\n".join(lines) + "\n", "packages/pkg/tests/test_x.py")
    assert found == {"packages/pkg/tests/test_x.py": expected}
